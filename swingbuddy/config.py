"""Load config.yaml and reject missing, misspelled or wrongly typed settings."""
from datetime import date

import yaml

NUMBER = (int, float)
SCHEMA = {
    "universe": {
        "min_price": NUMBER,
        "min_avg_dollar_volume": NUMBER,
        "dollar_volume_window": int,
        "max_stale_days": int,
    },
    "shariah": {"enabled": bool},
    "data": {"start": str, "cache_dir": str, "cache_max_age_hours": NUMBER,
             "sec_cache_dir": str},
}


class ConfigError(ValueError):
    pass


def _check_keys(found, expected, where):
    if not isinstance(found, dict):
        raise ConfigError(f"{where} must be a section with settings")
    missing = sorted(set(expected) - set(found))
    unknown = sorted(set(found) - set(expected), key=str)
    if missing or unknown:
        raise ConfigError(f"{where}: missing {missing}, unknown {unknown}")


def load_config(path):
    with open(path, encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    _check_keys(config, SCHEMA, "config")
    for section, keys in SCHEMA.items():
        _check_keys(config[section], keys, section)
        for key, kind in keys.items():
            value = config[section][key]
            # bool is a subclass of int in Python, so check it separately
            if not isinstance(value, kind) or (isinstance(value, bool) and kind is not bool):
                raise ConfigError(f"{section}.{key} has the wrong type: {value!r}")
            if kind in (int, NUMBER) and value < 0:
                raise ConfigError(f"{section}.{key} cannot be negative")
    if config["universe"]["dollar_volume_window"] < 1:
        raise ConfigError("universe.dollar_volume_window must be at least 1")
    try:
        date.fromisoformat(config["data"]["start"])
    except ValueError as error:
        raise ConfigError("data.start must look like 2010-01-01") from error
    if config["shariah"]["enabled"]:
        raise ConfigError("Shariah screening is not built yet; set shariah.enabled to false")
    return config
