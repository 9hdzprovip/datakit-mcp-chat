"""SQL that builds ad_facts and the agg_* comparison tables."""

import unittest


class FactsSqlTest(unittest.TestCase):
    def test_scope_uses_named_parameters(self):
        from ads.crawler import facts
        for sql in (facts.REGION_SETS_SQL[1], facts.INSERT_SQL):
            for name in ("%(regions)s", "%(start)s", "%(end)s"):
                self.assertIn(name, sql)

    def test_insert_columns_match_ddl(self):
        from ads.crawler import facts
        ddl = facts.DDL_PATH.read_text(encoding="utf-8")
        table = ddl.split("CREATE TABLE IF NOT EXISTS ad_facts (", 1)[1].split(") PARTITION BY", 1)[0]
        columns = [line.split()[0] for line in table.splitlines()
                   if line.strip() and not line.strip().startswith(("--", "PRIMARY"))]
        self.assertEqual(list(facts.FACT_COLUMNS), columns)
        self.assertIn(f"({', '.join(facts.FACT_COLUMNS)})", facts.INSERT_SQL)


class AggregateSqlTest(unittest.TestCase):
    def test_every_table_is_filled_once(self):
        from ads.crawler import aggregates as agg
        self.assertEqual(sorted(t for t, _ in agg.FILL_SQL), sorted(agg.AGG_TABLES))


if __name__ == "__main__":
    unittest.main()
