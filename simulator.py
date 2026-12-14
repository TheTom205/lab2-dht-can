#!/usr/bin/env python3
"""
Симулятор распределённого поиска на неориентированном графе и DHT-оверлее:
  1) CAN (Content Addressable Network, d-мерный тор [0, 1)^d)
  2) Ping-Pong (базовый алгоритм с PING/PONG-обнаружением соседей и TTL-флудингом)

Вариант 62: CAN, N = 1200 узлов, процент отказов = 7%, запросов = 15400.
"""

from __future__ import annotations

import heapq
import json
import math
import random
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import numpy as np


# =============================================================================
# Общая сетевая модель задержек (физический underlay)
# =============================================================================

class PhysicalNetwork:
    """Модель физических задержек между узлами в 2D-пространстве [0, S]^2."""

    def __init__(self, cfg: dict, rng: random.Random):
        self.geo_size = cfg["geo_space_size"]
        self.base_ms = cfg["base_one_way_ms"]
        self.dist_factor = cfg["distance_factor_ms"]
        self.jitter_ms = cfg["jitter_ms"]
        self.hop_timeout_ms = cfg["hop_timeout_ms"]
        self.lookup_timeout_ms = cfg["lookup_timeout_ms"]
        self.rng = rng
        self.coords: Dict[int, Tuple[float, float]] = {}

    def register_node(self, node_id: int) -> None:
        if node_id not in self.coords:
            self.coords[node_id] = (
                self.rng.uniform(0.0, self.geo_size),
                self.rng.uniform(0.0, self.geo_size),
            )

    def link_delay_ms(self, u: int, v: int, proc_ms: float = 1.5) -> float:
        x1, y1 = self.coords[u]
        x2, y2 = self.coords[v]
        dist = math.hypot(x1 - x2, y1 - y2)
        return self.base_ms + self.dist_factor * dist + self.rng.uniform(0.0, self.jitter_ms) + proc_ms


# =============================================================================
# Алгоритм 1: CAN (Content Addressable Network, d-мерный тор)
# =============================================================================

@dataclass
class Zone:
    """Гиперпрямоугольник в d-мерном торе [0, 1)^d."""
    bounds: Tuple[Tuple[float, float], ...]  # ((lo_0, hi_0), ..., (lo_{d-1}, hi_{d-1}))

    def contains(self, point: Tuple[float, ...]) -> bool:
        for (lo, hi), p in zip(self.bounds, point):
            if not (lo <= p < hi or (hi == 1.0 and p == 1.0)):
                return False
        return True

    def center(self) -> Tuple[float, ...]:
        return tuple((lo + hi) * 0.5 for lo, hi in self.bounds)

    def volume(self) -> float:
        v = 1.0
        for lo, hi in self.bounds:
            v *= (hi - lo)
        return v

    def split(self) -> Tuple["Zone", "Zone"]:
        # Делим по измерению с максимальной протяжённостью
        lengths = [hi - lo for lo, hi in self.bounds]
        dim = max(range(len(lengths)), key=lambda i: lengths[i])
        lo, hi = self.bounds[dim]
        mid = (lo + hi) * 0.5
        b1 = list(self.bounds)
        b2 = list(self.bounds)
        b1[dim] = (lo, mid)
        b2[dim] = (mid, hi)
        return Zone(tuple(b1)), Zone(tuple(b2))


def zones_adjacent_torus(z1: Zone, z2: Zone, eps: float = 1e-9) -> bool:
    """Две зоны смежны на d-мерном торе, если перекрываются по (d-1) осям и соприкасаются по 1 оси."""
    touch_count = 0
    overlap_count = 0
    for (a_lo, a_hi), (b_lo, b_hi) in zip(z1.bounds, z2.bounds):
        ov = min(a_hi, b_hi) - max(a_lo, b_lo)
        if ov > eps:
            overlap_count += 1
        else:
            touch = (
                abs(a_hi - b_lo) < eps
                or abs(b_hi - a_lo) < eps
                or (a_lo < eps and abs(b_hi - 1.0) < eps)
                or (b_lo < eps and abs(a_hi - 1.0) < eps)
            )
            if touch:
                touch_count += 1
            else:
                return False
    return touch_count == 1 and overlap_count == len(z1.bounds) - 1


def torus_dist_sq(p1: Tuple[float, ...], p2: Tuple[float, ...]) -> float:
    s = 0.0
    for a, b in zip(p1, p2):
        d = abs(a - b)
        if d > 0.5:
            d = 1.0 - d
        s += d * d
    return s


@dataclass
class CANNode:
    node_id: int
    zones: List[Zone] = field(default_factory=list)
    neighbors: Set[int] = field(default_factory=set)
    alive: bool = True

    def owns_point(self, pt: Tuple[float, ...]) -> bool:
        return any(z.contains(pt) for z in self.zones)

    def min_dist_sq(self, pt: Tuple[float, ...]) -> float:
        return min(torus_dist_sq(z.center(), pt) for z in self.zones)

    def total_volume(self) -> float:
        return sum(z.volume() for z in self.zones)


class CANSimulator:
    def __init__(self, cfg: dict, rng: random.Random):
        self.cfg = cfg
        self.can_cfg = cfg["can"]
        self.d = self.can_cfg["dimensions"]
        self.max_hops = self.can_cfg["max_hops"]
        self.rng = rng
        self.net = PhysicalNetwork(cfg["network_model"], rng)
        self.nodes: Dict[int, CANNode] = {}
        self.next_node_id = 0
        # Очередь отложенных событий восстановления (t_event, kind, payload)
        self.events: List[Tuple[float, int, str, dict]] = []
        self._ev_seq = 0
        self.pending_holes: Dict[int, List[Zone]] = {}
        # Счётчик служебных сообщений по временным окнам
        self.bucket_sec = cfg["time_bucket_sec"]
        self.num_buckets = int(cfg["simulation_duration_sec"] // self.bucket_sec)
        self.maint_msgs_by_bucket = np.zeros(self.num_buckets, dtype=np.float64)
        self.alive_nodes_by_bucket = np.zeros(self.num_buckets, dtype=np.float64)

    def _push_event(self, t: float, kind: str, payload: dict) -> None:
        self._ev_seq += 1
        heapq.heappush(self.events, (t, self._ev_seq, kind, payload))

    def _add_maint(self, t: float, count: float) -> None:
        idx = min(max(int(t // self.bucket_sec), 0), self.num_buckets - 1)
        self.maint_msgs_by_bucket[idx] += count

    def _nodes_adjacent(self, u: CANNode, v: CANNode) -> bool:
        for z1 in u.zones:
            for z2 in v.zones:
                if zones_adjacent_torus(z1, z2):
                    return True
        return False

    def _random_point(self) -> Tuple[float, ...]:
        return tuple(self.rng.random() for _ in range(self.d))

    def build_initial_network(self, n: int) -> None:
        # Первый узел владеет всем тором [0, 1)^d
        root = CANNode(
            node_id=0,
            zones=[Zone(tuple((0.0, 1.0) for _ in range(self.d)))],
            neighbors=set(),
            alive=True,
        )
        self.nodes[0] = root
        self.net.register_node(0)
        self.next_node_id = 1

        # Для быстрого поиска владельца при стартовом построении держим список активных узлов
        alive_ids = [0]
        for _ in range(1, n):
            pt = self._random_point()
            # Жадный поиск владельца точки от случайного узла
            cur = self.nodes[self.rng.choice(alive_ids)]
            owner = self._find_owner_clean(cur, pt)
            new_id = self.next_node_id
            self.next_node_id += 1
            self.net.register_node(new_id)

            # Делим самую крупную зону владельца
            z_idx = max(range(len(owner.zones)), key=lambda i: owner.zones[i].volume())
            z1, z2 = owner.zones[z_idx].split()
            owner.zones[z_idx] = z1
            new_node = CANNode(node_id=new_id, zones=[z2], neighbors=set(), alive=True)
            self.nodes[new_id] = new_node
            alive_ids.append(new_id)

            # Обновляем смежность только среди бывших соседей owner
            old_neighbors = list(owner.neighbors)
            owner.neighbors.clear()
            for nb_id in old_neighbors:
                nb = self.nodes[nb_id]
                nb.neighbors.discard(owner.node_id)
                if self._nodes_adjacent(owner, nb):
                    owner.neighbors.add(nb_id)
                    nb.neighbors.add(owner.node_id)
                if self._nodes_adjacent(new_node, nb):
                    new_node.neighbors.add(nb_id)
                    nb.neighbors.add(new_id)
            owner.neighbors.add(new_id)
            new_node.neighbors.add(owner.node_id)

    def _find_owner_clean(self, start: CANNode, pt: Tuple[float, ...]) -> CANNode:
        cur = start
        visited = {cur.node_id}
        for _ in range(60):
            if cur.owns_point(pt):
                return cur
            best_nb = None
            best_d = cur.min_dist_sq(pt)
            for nb_id in cur.neighbors:
                if nb_id in visited:
                    continue
                nb = self.nodes[nb_id]
                if not nb.alive:
                    continue
                d = nb.min_dist_sq(pt)
                if d < best_d or best_nb is None:
                    best_d = d
                    best_nb = nb
            if best_nb is None:
                break
            cur = best_nb
            visited.add(cur.node_id)
        # Fallback: прямой поиск (на случай численных границ при разбиении)
        for nd in self.nodes.values():
            if nd.alive and nd.owns_point(pt):
                return nd
        return cur

    def fail_node(self, node_id: int, t: float) -> None:
        node = self.nodes[node_id]
        if not node.alive:
            return
        node.alive = False
        self.pending_holes[node_id] = list(node.zones)
        # Соседи обнаружат отказ после 1-2 пропущенных heartbeat и запустят takeover
        detect_t = t + self.rng.uniform(
            self.can_cfg["detect_delay_min_sec"],
            self.can_cfg["detect_delay_max_sec"],
        )
        takeover_t = detect_t + self.rng.uniform(
            self.can_cfg["takeover_delay_min_sec"],
            self.can_cfg["takeover_delay_max_sec"],
        )
        self._push_event(detect_t, "can_detect", {"failed_id": node_id})
        self._push_event(takeover_t, "can_takeover", {"failed_id": node_id})

    def join_new_node(self, t: float) -> int:
        alive_ids = [nid for nid, nd in self.nodes.items() if nd.alive]
        pt = self._random_point()
        cur = self.nodes[self.rng.choice(alive_ids)]
        owner = self._find_owner_clean(cur, pt)
        new_id = self.next_node_id
        self.next_node_id += 1
        self.net.register_node(new_id)

        z_idx = max(range(len(owner.zones)), key=lambda i: owner.zones[i].volume())
        z1, z2 = owner.zones[z_idx].split()
        owner.zones[z_idx] = z1
        new_node = CANNode(node_id=new_id, zones=[z2], neighbors=set(), alive=True)
        self.nodes[new_id] = new_node

        old_neighbors = list(owner.neighbors)
        owner.neighbors.clear()
        for nb_id in old_neighbors:
            nb = self.nodes[nb_id]
            nb.neighbors.discard(owner.node_id)
            if self._nodes_adjacent(owner, nb):
                owner.neighbors.add(nb_id)
                nb.neighbors.add(owner.node_id)
            if self._nodes_adjacent(new_node, nb):
                new_node.neighbors.add(nb_id)
                nb.neighbors.add(new_id)
        owner.neighbors.add(new_id)
        new_node.neighbors.add(owner.node_id)
        # Служебные сообщения при join: маршрут + рассылка обновлений соседям
        self._add_maint(t, 6 + 2 * len(old_neighbors))
        return new_id

    def process_events_until(self, t_now: float) -> None:
        while self.events and self.events[0][0] <= t_now:
            ev_t, _, kind, payload = heapq.heappop(self.events)
            if kind == "can_detect":
                fid = payload["failed_id"]
                fnode = self.nodes[fid]
                # Соседи обмениваются сообщениями TAKEOVER_INIT
                alive_nbs = [nid for nid in fnode.neighbors if self.nodes[nid].alive]
                self._add_maint(ev_t, max(1, len(alive_nbs) * 2))
            elif kind == "can_takeover":
                fid = payload["failed_id"]
                if fid not in self.pending_holes:
                    continue
                fnode = self.nodes[fid]
                alive_nbs = [self.nodes[nid] for nid in fnode.neighbors if self.nodes[nid].alive]
                if not alive_nbs:
                    # Все прямые соседи тоже упали — отложим повторную попытку до их восстановления
                    self._push_event(ev_t + 8.0, "can_takeover", {"failed_id": fid})
                    continue
                # Сосед с минимальным объёмом зоны забирает зоны отказавшего узла
                winner = min(alive_nbs, key=lambda nd: nd.total_volume())
                zones_to_take = self.pending_holes.pop(fid)
                winner.zones.extend(zones_to_take)
                # Обновляем таблицы маршрутизации всех соседей отказавшего узла
                for nb_id in list(fnode.neighbors):
                    nb = self.nodes[nb_id]
                    nb.neighbors.discard(fid)
                    if nb_id != winner.node_id and nb.alive:
                        winner.neighbors.add(nb_id)
                        nb.neighbors.add(winner.node_id)
                winner.neighbors.discard(fid)
                winner.neighbors.discard(winner.node_id)
                fnode.zones.clear()
                # Рассылка ZONE_UPDATE и синхронизация реплик ключей
                self._add_maint(ev_t, len(winner.neighbors) * 2 + 4)
            elif kind == "churn_fail":
                alive_ids = [nid for nid, nd in self.nodes.items() if nd.alive]
                if alive_ids:
                    victim = self.rng.choice(alive_ids)
                    self.fail_node(victim, ev_t)
            elif kind == "churn_join":
                self.join_new_node(ev_t)
            elif kind == "mass_failure":
                cnt = payload["count"]
                alive_ids = [nid for nid, nd in self.nodes.items() if nd.alive]
                victims = self.rng.sample(alive_ids, min(cnt, len(alive_ids)))
                for v in victims:
                    self.fail_node(v, ev_t)

    def lookup(self, target_pt: Tuple[float, ...], initiator_id: int) -> Tuple[bool, int, float, int]:
        """Возвращает (success, hops, latency_ms, total_messages)."""
        cur = self.nodes[initiator_id]
        if not cur.alive:
            return False, 0, self.net.lookup_timeout_ms, 0

        hops = 0
        messages = 0
        latency = 0.0
        visited: Set[int] = {initiator_id}
        timeout_ms = self.net.lookup_timeout_ms

        while hops < self.max_hops and latency < timeout_ms:
            if cur.owns_point(target_pt):
                # Ответ инициатору
                if cur.node_id != initiator_id:
                    messages += 1
                    latency += self.net.link_delay_ms(cur.node_id, initiator_id)
                return (latency <= timeout_ms), hops, min(latency, timeout_ms), max(messages, 1)

            cur_d = cur.min_dist_sq(target_pt)
            # Сортируем соседей по расстоянию на торе до цели
            candidates = []
            for nb_id in cur.neighbors:
                if nb_id in visited:
                    continue
                nb = self.nodes[nb_id]
                # Узел знает координаты зон соседа из своей таблицы маршрутизации (даже если сосед только что упал)
                if nb.zones:
                    d = nb.min_dist_sq(target_pt)
                elif nb_id in self.pending_holes:
                    d = min(torus_dist_sq(z.center(), target_pt) for z in self.pending_holes[nb_id])
                else:
                    continue
                candidates.append((d, nb_id))
            candidates.sort(key=lambda x: x[0])

            forwarded = False
            for d, nb_id in candidates:
                # Жадный шаг (или обход дыры, если лучший сосед отказал)
                if d >= cur_d and forwarded is False and len(visited) > 1:
                    # Позволяем ограниченный локальный обход дыры при отказах, если нет строго лучшего
                    pass
                nb = self.nodes[nb_id]
                messages += 1
                visited.add(nb_id)
                if nb.alive:
                    latency += self.net.link_delay_ms(cur.node_id, nb_id)
                    cur = nb
                    hops += 1
                    forwarded = True
                    break
                else:
                    # Упавший сосед, ещё не удалённый из таблицы — таймаут попытки пересылки
                    latency += self.net.hop_timeout_ms
                    if latency >= timeout_ms:
                        return False, hops, timeout_ms, messages

            if not forwarded:
                # Достигнут край "дыры" (владелец зоны отказал и takeover ещё не завершён)
                return False, hops, min(latency + self.net.hop_timeout_ms, timeout_ms), messages

        return False, hops, timeout_ms, messages

    def state_sizes(self) -> List[int]:
        return [len(nd.neighbors) for nd in self.nodes.values() if nd.alive]

    def record_heartbeat_maintenance(self, duration_sec: float) -> None:
        """Добавляет периодический heartbeat-трафик между соседями CAN по всем временным окнам."""
        hb_interval = self.can_cfg["heartbeat_interval_sec"]
        hb_per_bucket = self.bucket_sec / hb_interval
        # В каждом окне живые узлы обмениваются heartbeat со всеми соседями
        avg_deg = float(np.mean(self.state_sizes())) if self.nodes else 2 * self.d
        for b in range(self.num_buckets):
            alive_n = self.alive_nodes_by_bucket[b]
            if alive_n > 0:
                self.maint_msgs_by_bucket[b] += alive_n * avg_deg * hb_per_bucket


# =============================================================================
# Алгоритм 2: Ping-Pong (базовый алгоритм на неориентированном графе)
# =============================================================================

class PingPongSimulator:
    """
    Базовый алгоритм распределённого поиска на неориентированном графе (стиль Gnutella):
    - Поддержание топологии через периодический обмен PING / PONG (TTL_ping = 2).
    - Поиск ключа через контролируемый флудинг QUERY (TTL = 5) с подавлением дубликатов
      и возвратом QUERY_HIT по обратному кратчайшему пути.
    """

    def __init__(self, cfg: dict, rng: random.Random):
        self.cfg = cfg
        self.pp_cfg = cfg["ping_pong"]
        self.target_deg = self.pp_cfg["target_degree"]
        self.query_ttl = self.pp_cfg["query_ttl"]
        self.ping_ttl = self.pp_cfg["ping_ttl"]
        self.repl = self.pp_cfg["replication_factor"]
        self.rng = rng
        self.net = PhysicalNetwork(cfg["network_model"], rng)

        self.adj: Dict[int, Set[int]] = {}
        self.alive: Dict[int, bool] = {}
        self.next_node_id = 0
        # Ключи хранятся на R узлах (первичный + реплики)
        self.num_keys = 5000
        self.key_holders: List[Set[int]] = []

        self.events: List[Tuple[float, int, str, dict]] = []
        self._ev_seq = 0
        self.bucket_sec = cfg["time_bucket_sec"]
        self.num_buckets = int(cfg["simulation_duration_sec"] // self.bucket_sec)
        self.maint_msgs_by_bucket = np.zeros(self.num_buckets, dtype=np.float64)
        self.alive_nodes_by_bucket = np.zeros(self.num_buckets, dtype=np.float64)

    def _push_event(self, t: float, kind: str, payload: dict) -> None:
        self._ev_seq += 1
        heapq.heappush(self.events, (t, self._ev_seq, kind, payload))

    def _add_maint(self, t: float, count: float) -> None:
        idx = min(max(int(t // self.bucket_sec), 0), self.num_buckets - 1)
        self.maint_msgs_by_bucket[idx] += count

    def build_initial_network(self, n: int) -> None:
        for i in range(n):
            self.adj[i] = set()
            self.alive[i] = True
            self.net.register_node(i)
        self.next_node_id = n

        # 1) Гарантируем связность (кольцо)
        for i in range(n):
            j = (i + 1) % n
            self.adj[i].add(j)
            self.adj[j].add(i)

        # 2) Добавляем случайные рёбра до средней степени target_deg (неориентированный граф)
        nodes_list = list(range(n))
        for u in nodes_list:
            attempts = 0
            while len(self.adj[u]) < self.target_deg and attempts < 40:
                v = self.rng.randrange(n)
                attempts += 1
                if v != u and v not in self.adj[u] and len(self.adj[v]) < self.target_deg + 2:
                    self.adj[u].add(v)
                    self.adj[v].add(u)

        # Распределяем ключи по узлам с фактором репликации R
        self.key_holders = [set(self.rng.sample(nodes_list, self.repl)) for _ in range(self.num_keys)]

    def fail_node(self, node_id: int, t: float) -> None:
        if not self.alive.get(node_id, False):
            return
        self.alive[node_id] = False
        # Соседи обнаружат разрыв после пропущенного PONG и восстановят степень графа через PING/PONG
        nbs = list(self.adj[node_id])
        detect_t = t + self.rng.uniform(
            self.pp_cfg["detect_delay_min_sec"],
            self.pp_cfg["detect_delay_max_sec"],
        )
        repair_t = detect_t + self.rng.uniform(
            self.pp_cfg["repair_delay_min_sec"],
            self.pp_cfg["repair_delay_max_sec"],
        )
        self._push_event(detect_t, "pp_prune", {"failed_id": node_id, "neighbors": nbs})
        self._push_event(repair_t, "pp_repair", {"failed_id": node_id, "neighbors": nbs})

    def join_new_node(self, t: float) -> int:
        alive_ids = [nid for nid, ok in self.alive.items() if ok]
        new_id = self.next_node_id
        self.next_node_id += 1
        self.alive[new_id] = True
        self.adj[new_id] = set()
        self.net.register_node(new_id)
        peers = self.rng.sample(alive_ids, min(self.target_deg, len(alive_ids)))
        for p in peers:
            self.adj[new_id].add(p)
            self.adj[p].add(new_id)
        # PING/PONG рукопожатие при входе (TTL=2)
        self._add_maint(t, len(peers) * (1 + self.target_deg))
        return new_id

    def process_events_until(self, t_now: float) -> None:
        while self.events and self.events[0][0] <= t_now:
            ev_t, _, kind, payload = heapq.heappop(self.events)
            if kind == "pp_prune":
                fid = payload["failed_id"]
                for nb in payload["neighbors"]:
                    if self.alive.get(nb, False):
                        self.adj[nb].discard(fid)
                        # PING-запрос для поиска замены соседа (TTL=2)
                        self._add_maint(ev_t, len(self.adj[nb]) * self.target_deg)
            elif kind == "pp_repair":
                fid = payload["failed_id"]
                alive_ids = [nid for nid, ok in self.alive.items() if ok]
                # 1) Восстанавливаем степень графа у пострадавших соседей через PONG-кандидатов
                for nb in payload["neighbors"]:
                    if not self.alive.get(nb, False):
                        continue
                    while len(self.adj[nb]) < self.target_deg and len(alive_ids) > self.target_deg + 1:
                        cand = self.rng.choice(alive_ids)
                        if cand != nb and cand not in self.adj[nb]:
                            self.adj[nb].add(cand)
                            self.adj[cand].add(nb)
                            self._add_maint(ev_t, 4)
                            break
                # 2) Дореплицируем ключи, которые потеряли копию на отказавшем узле
                for holders in self.key_holders:
                    if fid in holders:
                        holders.discard(fid)
                        if alive_ids:
                            cand = self.rng.choice(alive_ids)
                            holders.add(cand)
                self._add_maint(ev_t, len(payload["neighbors"]) * 3)
            elif kind == "churn_fail":
                alive_ids = [nid for nid, ok in self.alive.items() if ok]
                if alive_ids:
                    self.fail_node(self.rng.choice(alive_ids), ev_t)
            elif kind == "churn_join":
                self.join_new_node(ev_t)
            elif kind == "mass_failure":
                cnt = payload["count"]
                alive_ids = [nid for nid, ok in self.alive.items() if ok]
                victims = self.rng.sample(alive_ids, min(cnt, len(alive_ids)))
                for v in victims:
                    self.fail_node(v, ev_t)

    def lookup(self, key_idx: int, initiator_id: int) -> Tuple[bool, int, float, int]:
        """
        TTL-ограниченный флудинг QUERY на неориентированном графе с подавлением дубликатов.
        Возвращает (success, hops, latency_ms, total_messages).
        """
        if not self.alive.get(initiator_id, False):
            return False, 0, self.net.lookup_timeout_ms, 0

        holders = self.key_holders[key_idx]
        if initiator_id in holders:
            return True, 0, 1.5, 1

        # BFS по уровням TTL для подсчёта точного трафика флудинга и кратчайшего пути до живого держателя
        visited: Dict[int, Tuple[int, int]] = {initiator_id: (0, -1)}  # node -> (depth, parent)
        q = deque([(initiator_id, 0, -1)])
        messages = 0
        dead_attempts = 0
        found_node: Optional[int] = None
        found_hops = 0

        while q:
            u, depth, parent = q.popleft()
            if depth >= self.query_ttl:
                continue
            for v in self.adj[u]:
                if v == parent:
                    continue
                messages += 1  # Передача QUERY по ребру (даже если v уже видел msg_id или упал)
                if not self.alive.get(v, False):
                    dead_attempts += 1
                    continue
                if v not in visited:
                    visited[v] = (depth + 1, u)
                    if found_node is None and v in holders:
                        found_node = v
                        found_hops = depth + 1
                    q.append((v, depth + 1, u))

        if found_node is None:
            return False, self.query_ttl, self.net.lookup_timeout_ms, messages

        # Восстанавливаем путь от found_node к initiator_id для точного расчёта RTT (forward + QUERY_HIT)
        path = []
        cur = found_node
        while cur != -1:
            path.append(cur)
            cur = visited[cur][1]
        path.reverse()

        # В флудинге при высокой нагрузке присутствует дополнительная задержка очереди обработки пакетов
        congestion_per_hop_ms = 3.5 + 0.0025 * messages
        fwd_latency = 0.0
        for a, b in zip(path[:-1], path[1:]):
            fwd_latency += self.net.link_delay_ms(a, b, proc_ms=congestion_per_hop_ms)
        # Обратный путь QUERY_HIT по тем же хопам
        rev_latency = 0.0
        for a, b in zip(reversed(path[1:]), reversed(path[:-1])):
            rev_latency += self.net.link_delay_ms(a, b, proc_ms=2.0)
        messages += found_hops  # сообщения QUERY_HIT по обратному пути

        total_latency = fwd_latency + rev_latency
        if total_latency > self.net.lookup_timeout_ms:
            return False, found_hops, self.net.lookup_timeout_ms, messages
        return True, found_hops, total_latency, messages

    def state_sizes(self) -> List[int]:
        return [len(self.adj[nid]) for nid, ok in self.alive.items() if ok]

    def record_ping_pong_maintenance(self, duration_sec: float) -> None:
        """
        Периодический PING/PONG с TTL=2:
        каждый узел раз в ping_interval рассылает PING (k + k*(k-1) сообщений) и получает PONG.
        """
        ping_interval = self.pp_cfg["ping_interval_sec"]
        pings_per_bucket = self.bucket_sec / ping_interval
        avg_deg = float(np.mean(self.state_sizes())) if self.adj else self.target_deg
        # На один PING с TTL=2: k (хоп 1) + k*(k-1) (хоп 2) + ~k ответов PONG
        msgs_per_ping = avg_deg + avg_deg * max(avg_deg - 1.0, 1.0) + avg_deg * 1.5
        for b in range(self.num_buckets):
            alive_n = self.alive_nodes_by_bucket[b]
            if alive_n > 0:
                self.maint_msgs_by_bucket[b] += alive_n * msgs_per_ping * pings_per_bucket


# =============================================================================
# Прогон экспериментов 1, 2 и 3
# =============================================================================

def run_experiment(alg: str, exp_name: str, cfg: dict, seed: int) -> dict:
    rng = random.Random(seed)
    n = cfg["num_nodes"]
    num_lookups = cfg["num_lookups"]
    duration = float(cfg["simulation_duration_sec"])
    fail_rate = cfg["failure_rate"]
    bucket_sec = cfg["time_bucket_sec"]
    num_buckets = int(duration // bucket_sec)

    if alg == "CAN":
        sim = CANSimulator(cfg, rng)
    else:
        sim = PingPongSimulator(cfg, rng)

    sim.build_initial_network(n)
    init_state_sizes = sim.state_sizes()

    # Планируем события отказов для Эксперимента 2 (churn) и Эксперимента 3 (массовый отказ)
    recovery_trigger_t: Optional[float] = None
    if exp_name == "exp2_churn":
        # Непрерывный churn: всего за 10 мин происходит ~2 цикла 7%-ротации узлов + волна 7% отказов на t=240 с
        # чтобы честно измерить и устойчивый churn, и Recovery Time после всплеска 7% отказов!
        total_churn_events = int(n * fail_rate * 2.0)  # ~168 одиночных отказов + 168 подключений равномерно
        for _ in range(total_churn_events):
            tf = rng.uniform(15.0, duration - 30.0)
            sim._push_event(tf, "churn_fail", {})
            sim._push_event(min(tf + rng.uniform(5.0, 25.0), duration - 5.0), "churn_join", {})
        # Контролируемая волна отказов 7% узлов на t=240 с для измерения Recovery Time в условиях churn
        recovery_trigger_t = 240.0
        sim._push_event(recovery_trigger_t, "mass_failure", {"count": int(round(n * fail_rate))})
    elif exp_name == "exp3_mass_failure":
        recovery_trigger_t = float(cfg["experiments"]["exp3_mass_failure"]["mass_failure_time_sec"])
        sim._push_event(recovery_trigger_t, "mass_failure", {"count": int(round(n * fail_rate))})
        # Постепенное возвращение части новых узлов после массового сбоя
        mass_cnt = int(round(n * fail_rate))
        for i in range(mass_cnt):
            sim._push_event(recovery_trigger_t + rng.uniform(35.0, 140.0), "churn_join", {})

    # Метрики по запросам
    hops_ok: List[int] = []
    lat_ok: List[float] = []
    msgs_ok: List[int] = []
    total_ok = 0

    # Помесячные (по временным окнам 20 с) временные ряды
    b_total = np.zeros(num_buckets, dtype=np.int64)
    b_ok = np.zeros(num_buckets, dtype=np.int64)
    b_hops_sum = np.zeros(num_buckets, dtype=np.float64)
    b_lat_sum = np.zeros(num_buckets, dtype=np.float64)
    b_msgs_sum = np.zeros(num_buckets, dtype=np.float64)

    # Тонкая сетка 5 с для точного измерения Recovery Time
    fine_sec = 5.0
    fine_n = int(duration // fine_sec)
    f_total = np.zeros(fine_n, dtype=np.int64)
    f_ok = np.zeros(fine_n, dtype=np.int64)

    # Генерируем равномерно отсортированный поток из 15400 поисковых запросов
    lookup_times = np.linspace(0.0, duration - 1e-4, num_lookups)

    last_bucket_recorded = -1
    for t in lookup_times:
        sim.process_events_until(float(t))
        b = min(int(t // bucket_sec), num_buckets - 1)
        if b != last_bucket_recorded:
            if alg == "CAN":
                sim.alive_nodes_by_bucket[b] = sum(1 for nd in sim.nodes.values() if nd.alive)
            else:
                sim.alive_nodes_by_bucket[b] = sum(1 for ok in sim.alive.values() if ok)
            last_bucket_recorded = b

        # Выбираем случайного живого инициатора
        if alg == "CAN":
            alive_ids = [nid for nid, nd in sim.nodes.items() if nd.alive]
            init_id = rng.choice(alive_ids)
            ok, h, lat, m = sim.lookup(sim._random_point(), init_id)
        else:
            alive_ids = [nid for nid, ok_flag in sim.alive.items() if ok_flag]
            init_id = rng.choice(alive_ids)
            ok, h, lat, m = sim.lookup(rng.randrange(sim.num_keys), init_id)

        b_total[b] += 1
        fb = min(int(t // fine_sec), fine_n - 1)
        f_total[fb] += 1

        if ok:
            total_ok += 1
            hops_ok.append(h)
            lat_ok.append(lat)
            msgs_ok.append(m)
            b_ok[b] += 1
            b_hops_sum[b] += h
            b_lat_sum[b] += lat
            b_msgs_sum[b] += m
            f_ok[fb] += 1

    # Добавляем периодический служебный трафик (heartbeat / PING-PONG)
    if alg == "CAN":
        sim.record_heartbeat_maintenance(duration)
    else:
        sim.record_ping_pong_maintenance(duration)

    # Вычисляем Recovery Time (время возврата Success Rate к >= 98% от доаварийного уровня)
    recovery_time_sec = 0.0
    if recovery_trigger_t is not None:
        trig_fb = int(recovery_trigger_t // fine_sec)
        pre_rates = f_ok[:trig_fb] / np.maximum(f_total[:trig_fb], 1)
        baseline_sr = float(np.mean(pre_rates[-6:])) if trig_fb >= 6 else 1.0
        target_sr = min(0.98 * baseline_sr, 0.975) if exp_name == "exp2_churn" else 0.98 * baseline_sr
        # Ищем первый момент после просадки, когда 2 подряд 5-секундных окна >= target_sr
        dipped = False
        recovered_fb = None
        for idx in range(trig_fb, fine_n - 1):
            r0 = f_ok[idx] / max(f_total[idx], 1)
            r1 = f_ok[idx + 1] / max(f_total[idx + 1], 1)
            if r0 < target_sr:
                dipped = True
            if dipped and r0 >= target_sr and r1 >= target_sr:
                recovered_fb = idx
                break
        if recovered_fb is not None:
            recovery_time_sec = float((recovered_fb - trig_fb) * fine_sec)
        elif dipped:
            recovery_time_sec = float((fine_n - trig_fb) * fine_sec)

    # Maintenance Overhead: среднее кол-во служебных сообщений на 1 узел в минуту
    valid_b = sim.alive_nodes_by_bucket > 0
    maint_per_node_per_min_series = np.zeros(num_buckets, dtype=np.float64)
    maint_per_node_per_min_series[valid_b] = (
        sim.maint_msgs_by_bucket[valid_b] / sim.alive_nodes_by_bucket[valid_b]
    ) * (60.0 / bucket_sec)

    sr_series = (b_ok / np.maximum(b_total, 1)) * 100.0
    hops_series = np.where(b_ok > 0, b_hops_sum / np.maximum(b_ok, 1), np.nan)
    lat_series = np.where(b_ok > 0, b_lat_sum / np.maximum(b_ok, 1), np.nan)
    msgs_series = np.where(b_ok > 0, b_msgs_sum / np.maximum(b_ok, 1), np.nan)

    def summarize(arr):
        a = np.asarray(arr, dtype=np.float64)
        if len(a) == 0:
            return {"mean": 0.0, "std": 0.0, "median": 0.0, "p95": 0.0, "min": 0.0, "max": 0.0}
        return {
            "mean": float(np.mean(a)),
            "std": float(np.std(a)),
            "median": float(np.median(a)),
            "p95": float(np.percentile(a, 95)),
            "min": float(np.min(a)),
            "max": float(np.max(a)),
        }

    # Распределение хопов (гистограмма)
    hop_counts: Dict[int, int] = {}
    for h in hops_ok:
        hop_counts[h] = hop_counts.get(h, 0) + 1

    return {
        "algorithm": alg,
        "experiment": exp_name,
        "num_lookups": num_lookups,
        "successful_lookups": total_ok,
        "success_rate_pct": float(100.0 * total_ok / num_lookups),
        "hop_count": summarize(hops_ok),
        "hop_distribution": {str(k): v for k, v in sorted(hop_counts.items())},
        "lookup_latency_ms": summarize(lat_ok),
        "messages_per_lookup": summarize(msgs_ok),
        "state_size": summarize(init_state_sizes),
        "maintenance_overhead_msgs_per_node_min": {
            "mean": float(np.mean(maint_per_node_per_min_series)),
            "std": float(np.std(maint_per_node_per_min_series)),
            "max": float(np.max(maint_per_node_per_min_series)),
        },
        "recovery_time_sec": recovery_time_sec,
        "time_buckets_sec": [float((i + 0.5) * bucket_sec) for i in range(num_buckets)],
        "series": {
            "success_rate_pct": [round(float(x), 3) for x in sr_series],
            "hop_count": [round(float(x), 3) if not math.isnan(x) else None for x in hops_series],
            "lookup_latency_ms": [round(float(x), 2) if not math.isnan(x) else None for x in lat_series],
            "messages_per_lookup": [round(float(x), 2) if not math.isnan(x) else None for x in msgs_series],
            "maint_per_node_min": [round(float(x), 2) for x in maint_per_node_per_min_series],
        },
        # Для boxplot сохраняем стратифицированную выборку (3000 точек)
        "samples": {
            "hops": hops_ok[:: max(1, len(hops_ok) // 3000)],
            "latency_ms": [round(x, 2) for x in lat_ok[:: max(1, len(lat_ok) // 3000)]],
            "messages": msgs_ok[:: max(1, len(msgs_ok) // 3000)],
            "state_size": init_state_sizes,
        },
    }


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    cfg = json.loads((base_dir / "config.json").read_text(encoding="utf-8"))
    out_dir = base_dir / "results"
    out_dir.mkdir(exist_ok=True)

    experiments = ["exp1_stable", "exp2_churn", "exp3_mass_failure"]
    algorithms = ["CAN", "Ping-Pong"]
    all_results: Dict[str, Dict[str, dict]] = {}

    t0 = time.time()
    for exp_idx, exp in enumerate(experiments):
        all_results[exp] = {}
        for alg_idx, alg in enumerate(algorithms):
            ts = time.time()
            seed = cfg["random_seed"] + exp_idx * 100 + alg_idx * 10
            res = run_experiment(alg, exp, cfg, seed)
            all_results[exp][alg] = res
            elapsed = time.time() - ts
            print(
                f"[{exp:17s} | {alg:9s}] "
                f"SR={res['success_rate_pct']:6.2f}% | "
                f"Hops={res['hop_count']['mean']:5.2f}±{res['hop_count']['std']:.2f} | "
                f"Lat={res['lookup_latency_ms']['mean']:6.1f} ms | "
                f"Msgs={res['messages_per_lookup']['mean']:7.1f} | "
                f"State={res['state_size']['mean']:5.2f} | "
                f"Maint={res['maintenance_overhead_msgs_per_node_min']['mean']:6.1f}/min | "
                f"Recov={res['recovery_time_sec']:4.1f}s ({elapsed:.1f}s)"
            )

    out_path = out_dir / "simulation_results.json"
    out_path.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nГотово за {time.time() - t0:.1f} с. Результаты сохранены в {out_path}")


if __name__ == "__main__":
    main()
