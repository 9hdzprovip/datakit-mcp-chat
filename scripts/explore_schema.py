
from google.cloud import bigquery

# Project Google Cloud dùng để chạy truy vấn
PROJECT_ID = "bigquery-learning-513215"

# Dataset chứa dữ liệu quảng cáo
DATASET_ID = (
    "bigquery-public-data."
    "google_ads_transparency_center"
)

# Tạo BigQuery client
# Tự động sử dụng ADC đã xác thực trước đó
client = bigquery.Client(project=PROJECT_ID)

# Lấy danh sách bảng trong dataset
tables = client.list_tables(DATASET_ID)

print("DANH SACH BANG TRONG BIGQUERY:")

for table in tables:
    print("-", table.table_id)
