"""Build PostgreSQL from a request (measures x group_by x filters) and the semantic model. Pure functions, no database.

Avoiding double counting: every measure has a base entity (the row being counted). The compiler joins from that entity
to the entities of the dimensions and filters along the relationship tree:
- only UP (many -> one): each base row has exactly one value per dimension -> plain aggregation, shares add up.
- some step DOWN (one -> many, "fan-out"): one base row can meet several child rows. The compiler takes DISTINCT
  (group values, base key) before aggregating, so each base row counts ONCE per group but may sit in several groups
  -> no share_percent, plus a note (overlap).
User values always go through %s parameters; table and column names were validated by the spec (IDENT).

Modules, in dependency order: request -> joins -> dimensions, measures -> notes -> stats.
"""

from .dimensions import FILTER_OPS, PART_OPS, bucket_labels, dimension_sql, filter_sql
from .joins import JoinTree, alias, tree_path
from .measures import scope_redundant
from .request import CompileError, Compiled, Filter, GroupBy, Request, parse_request
from .stats import compile_stats

__all__ = ["FILTER_OPS", "PART_OPS", "CompileError", "Compiled", "Filter", "GroupBy", "JoinTree", "Request", "alias",
           "bucket_labels", "compile_stats", "dimension_sql", "filter_sql", "parse_request", "scope_redundant",
           "tree_path"]
