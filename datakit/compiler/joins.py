"""Join tree: which entities a query needs and whether joining them fans out."""

from collections import deque

from ..naming import q, table_sql
from .request import CompileError


def tree_path(m, start, target):
    """Path in the relationship tree: [(next entity, 'up'/'down', relationship)]. None if not connected."""
    adjacent = {name: [] for name in m.entities}
    for r in m.relationships:
        adjacent[r.from_entity].append((r.to, "up", r))
        adjacent[r.to].append((r.from_entity, "down", r))
    prev = {start: None}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        if current == target:
            break
        for nxt, direction, r in adjacent[current]:
            if nxt not in prev:
                prev[nxt] = (current, direction, r)
                queue.append(nxt)
    if target not in prev:
        return None
    steps, node = [], target
    while prev[node] is not None:
        parent, direction, r = prev[node]
        steps.append((node, direction, r))
        node = parent
    return steps[::-1]


def alias(entity):
    return q(f"t_{entity}")


class JoinTree:
    """Entities to join, starting from the base entity; remembers whether any step goes down (fan-out)."""

    def __init__(self, m, dataset, base):
        self.m, self.dataset, self.base = m, dataset, base
        self.joined = {base}
        self.joins = []
        self.fanout = False

    def need(self, entity):
        path = tree_path(self.m, self.base, entity)
        if path is None:
            raise CompileError(f"'{entity}' không nối được với '{self.base}' qua quan hệ đã khai báo")
        current = self.base
        for nxt, direction, r in path:
            if direction == "down":
                self.fanout = True
            if nxt not in self.joined:
                # The target of a relationship always has a one-column key (checked by the spec).
                if direction == "up":   # current has a foreign key to nxt
                    key = self.m.entities[nxt].key_columns[0]
                    on = f"{alias(nxt)}.{q(key)} = {alias(current)}.{q(r.from_column)}"
                else:                   # nxt has a foreign key to current
                    key = self.m.entities[current].key_columns[0]
                    on = f"{alias(nxt)}.{q(r.from_column)} = {alias(current)}.{q(key)}"
                self.joins.append(f"LEFT JOIN {table_sql(self.dataset, nxt)} {alias(nxt)} ON {on}")
                self.joined.add(nxt)
            current = nxt

    def from_sql(self):
        return " ".join([f"FROM {table_sql(self.dataset, self.base)} {alias(self.base)}", *self.joins])
