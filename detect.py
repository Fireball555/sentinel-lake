"""Rule-based detection, scored against the labels.

A rule may only look at what the connection did. It never reads `label`,
because in real traffic nobody has labelled the attack yet. The label is used
afterwards, to measure:

  precision = of the connections the rule flagged, how many were that attack
  recall    = of all connections with that attack, how many the rule flagged
"""

from common import TABLE, get_spark, load_table

RULES = {
    "SYN flood": {
        "why": "Connections that never complete (S0), when nearly all recent ones failed too",
        "where": "flag = 'S0' AND serror_rate >= 0.9",
        "attacks": ["neptune"],
    },
    "ICMP flood": {
        "why": "Many large ping replies to the same host",
        "where": "protocol_type = 'icmp' AND service = 'ecr_i' AND src_bytes >= 500 AND count >= 10",
        "attacks": ["smurf"],
    },
    "Scanning": {
        "why": "Almost no data sent, spread over many services, or tiny pings",
        "where": (
            "src_bytes <= 20 AND dst_bytes = 0 AND serror_rate < 0.9 "
            "AND (dst_host_diff_srv_rate >= 0.3 OR service = 'eco_i')"
        ),
        "attacks": ["satan", "ipsweep", "portsweep", "nmap", "mscan", "saint"],
    },
    "Password guessing": {
        "why": "Failed logins and no successful one",
        "where": "num_failed_logins > 0 AND logged_in = 0",
        "attacks": ["guess_passwd"],
    },
    "Root access": {
        "why": "A root shell was opened",
        "where": "root_shell = 1",
        "attacks": ["buffer_overflow", "rootkit", "loadmodule", "perl", "ps", "sqlattack", "xterm"],
    },
}


def score(spark, rule):
    """Return (flagged, precision, recall) for one rule on the current view."""
    attacks = ", ".join(f"'{a}'" for a in rule["attacks"])
    row = spark.sql(f"""
        SELECT COUNT_IF({rule['where']})                          AS flagged,
               COUNT_IF(label IN ({attacks}))                     AS actual,
               COUNT_IF(({rule['where']}) AND label IN ({attacks})) AS caught
        FROM {TABLE}
    """).first()
    precision = row.caught / row.flagged if row.flagged else 0.0
    recall = row.caught / row.actual if row.actual else 0.0
    return row.flagged, precision, recall


def main():
    spark = get_spark("SentinelLake-Detect")
    for split in ("train", "test"):
        load_table(spark, split)
        print(f"\n{split.upper()}\n{'rule':<20}{'flagged':>9}{'precision':>11}{'recall':>9}")
        for name, rule in RULES.items():
            flagged, precision, recall = score(spark, rule)
            print(f"{name:<20}{flagged:>9,}{precision:>11.1%}{recall:>9.1%}")
    spark.stop()


if __name__ == "__main__":
    main()
