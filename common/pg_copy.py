"""CSV encoding for PostgreSQL COPY, used by both loaders."""

import io


def batch_to_csv(batch):
    """pyarrow.RecordBatch -> CSV for COPY: values quoted, NULL empty without quotes (so it differs from '')."""
    import pyarrow.csv as pacsv     # imported here: the MCP images contain common/ but not pyarrow

    buffer = io.BytesIO()
    pacsv.write_csv(batch, buffer, write_options=pacsv.WriteOptions(include_header=False,
                                                                     quoting_style="all_valid"))
    return buffer.getvalue()
