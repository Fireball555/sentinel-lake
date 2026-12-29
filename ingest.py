"""Load the NSL-KDD CSV files into Delta tables, one for train and one for test."""

import os

from common import RAW_PATHS, TABLE_PATHS, get_spark, read_csv


def main():
    spark = get_spark("SentinelLake-Ingest")
    for split, path in RAW_PATHS.items():
        if not os.path.exists(path):
            raise SystemExit(f"{path} not found. See 'Setup' in README.md.")
        df = read_csv(spark, path)
        df.write.format("delta").mode("overwrite").save(TABLE_PATHS[split])
        rows = spark.read.format("delta").load(TABLE_PATHS[split]).count()
        print(f"{split}: {rows:,} rows written to {TABLE_PATHS[split]}")
    spark.stop()


if __name__ == "__main__":
    main()
