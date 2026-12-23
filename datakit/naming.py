"""PostgreSQL names of a dataset. Identifiers are validated by the spec (IDENT), so double quotes are enough."""


def q(ident):
    return f'"{ident}"'


def schema_name(dataset):
    return f"ds_{dataset}"


def table_sql(dataset, entity):
    return f"{q(schema_name(dataset))}.{q(entity)}"
