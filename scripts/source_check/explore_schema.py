
from google.cloud import bigquery

from common.settings import BQ_PROJECT

# Google Cloud project used to run queries
PROJECT_ID = BQ_PROJECT

# Dataset holding the ads data
DATASET_ID = (
    "bigquery-public-data."
    "google_ads_transparency_center"
)

# Create the BigQuery client, using the existing ADC login
client = bigquery.Client(project=PROJECT_ID)

# List the tables of the dataset
tables = client.list_tables(DATASET_ID)

print("DANH SACH BANG TRONG BIGQUERY:")


# for table in tables:
#     print("-", table.table_id)

def print_fields(fields, prefix=""):
    for field in fields:
        print(
            f"  {prefix}{field.name} | "
            f"Type: {field.field_type} | "
            f"Mode: {field.mode}"
        )

        if field.fields:
            print_fields(
                field.fields,
                prefix + field.name + "."
            )


print("DANH SACH BANG VA SCHEMA:")

for table in client.list_tables(DATASET_ID):
    print(f"\n========== {table.table_id} ==========")

    table_info = client.get_table(table.reference)

    print_fields(table_info.schema)
