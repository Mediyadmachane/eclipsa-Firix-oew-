from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.core.config import get_settings
from app.ingestion.adapters import NasaEonetAdapter, NasaFirmsAdapter


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Optional live fetch from NASA EONET (public) and NASA FIRMS (requires MAP_KEY)."
        )
    )
    parser.add_argument("--days", type=int, default=5)
    parser.add_argument("--eonet-days", type=int, default=60)
    parser.add_argument(
        "--sensor",
        default="VIIRS_NOAA20_NRT",
        help="FIRMS sensor (VIIRS_NOAA20_NRT, VIIRS_NOAA21_NRT, VIIRS_SNPP_NRT, MODIS_NRT)",
    )
    parser.add_argument(
        "--bbox",
        default="-9.0,27.0,12.0,38.5",
        help="min_lon,min_lat,max_lon,max_lat (default: Algeria/North Africa)",
    )
    parser.add_argument("--out-dir", default="../data/live")
    args = parser.parse_args(argv)

    parts = [float(x.strip()) for x in args.bbox.split(",")]
    if len(parts) != 4:
        print("Error: --bbox must be min_lon,min_lat,max_lon,max_lat", file=sys.stderr)
        return 2
    bbox = (parts[0], parts[1], parts[2], parts[3])

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. NASA EONET (public, no API key needed)
    eonet = NasaEonetAdapter(days=args.eonet_days, bbox_lonlat=bbox)
    try:
        all_events = eonet.fetch_records(filter_region=False)
        regional_events = eonet.filter_bbox(all_events)
        eonet_file = out_dir / "eonet_live.json"
        eonet_file.write_text(
            json.dumps(
                {
                    "source": "nasa_eonet_v3",
                    "bbox": bbox,
                    "global_count": len(all_events),
                    "regional_count": len(regional_events),
                    "events": regional_events,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            f"[EONET] Fetched {len(all_events)} open wildfire events globally, "
            f"{len(regional_events)} in bbox {bbox} -> saved to {eonet_file}"
        )
    except Exception as exc:
        print(f"[EONET ERROR] {exc}", file=sys.stderr)

    # 2. NASA FIRMS (requires FIRMS_MAP_KEY)
    cfg = get_settings()
    firms = NasaFirmsAdapter(
        sensor=args.sensor, days=min(args.days, 5), bbox_lonlat=bbox, settings=cfg
    )
    st = firms.status()
    if not st.enabled:
        print(f"[FIRMS SKIPPED] {st.note}")
        return 0

    try:
        raw_csv = firms.fetch_raw_csv()
        firms_file = out_dir / "firms_live.csv"
        firms_file.write_text(raw_csv, encoding="utf-8")
        line_count = max(0, len(raw_csv.strip().splitlines()) - 1)
        print(f"[FIRMS] Fetched {line_count} detections -> saved to {firms_file}")
    except Exception as exc:
        print(f"[FIRMS ERROR] {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
