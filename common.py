"""Things every script shares: paths, columns, attack groups and the Spark session."""

import os

RAW_PATHS = {"train": "data/NSL_KDD_Train.csv", "test": "data/NSL_KDD_Test.csv"}
TABLE_PATHS = {"train": "delta-table/network_logs", "test": "delta-table/network_logs_test"}
TABLE = "network_logs"

# The CSV has no header row, so the 42 columns are named here.
COLUMNS = [
    "duration", "protocol_type", "service", "flag",
    "src_bytes", "dst_bytes", "land", "wrong_fragment", "urgent", "hot",
    "num_failed_logins", "logged_in", "num_compromised", "root_shell",
    "su_attempted", "num_root", "num_file_creations", "num_shells",
    "num_access_files", "num_outbound_cmds", "is_host_login", "is_guest_login",
    "count", "srv_count", "serror_rate", "srv_serror_rate",
    "rerror_rate", "srv_rerror_rate", "same_srv_rate", "diff_srv_rate",
    "srv_diff_host_rate", "dst_host_count", "dst_host_srv_count",
    "dst_host_same_srv_rate", "dst_host_diff_srv_rate",
    "dst_host_same_src_port_rate", "dst_host_srv_diff_host_rate",
    "dst_host_serror_rate", "dst_host_srv_serror_rate",
    "dst_host_rerror_rate", "dst_host_srv_rerror_rate",
    "label",
]


def get_spark(app_name, delta=True):
    """Start Spark. delta=False skips the Delta jars (the tests use plain CSV)."""
    from pyspark.sql import SparkSession

    builder = (
        SparkSession.builder.appName(app_name)
        .config("spark.driver.memory", "2g")
        # Stop Spark replacing ${env:NAME} in a query with a real secret.
        .config("spark.sql.variable.substitute", "false")
    )
    if delta:
        from delta import configure_spark_with_delta_pip

        builder = builder.config(
            "spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension"
        ).config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        builder = configure_spark_with_delta_pip(builder)
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def read_csv(spark, path):
    """Read a raw NSL-KDD file and name its columns."""
    df = spark.read.csv(path, header=False, inferSchema=True)
    if len(df.columns) < len(COLUMNS):
        raise ValueError(f"{path}: expected {len(COLUMNS)} columns, found {len(df.columns)}")
    return df.select(df.columns[: len(COLUMNS)]).toDF(*COLUMNS)


def load_table(spark, split="train"):
    """Register one Delta table as the SQL view `network_logs`."""
    path = TABLE_PATHS[split]
    if not os.path.isdir(path):
        raise SystemExit(f"{path} not found. Run: python ingest.py")
    df = spark.read.format("delta").load(path)
    df.createOrReplaceTempView(TABLE)
    return df
