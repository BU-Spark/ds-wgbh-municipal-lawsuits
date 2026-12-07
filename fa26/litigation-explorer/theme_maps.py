"""Create GBH-themed local copies of the existing statewide Plotly maps."""

from pathlib import Path
import re

BASE = Path(__file__).parent
SCALE = '"colorscale":[[0,"#f7f5f8"],[0.5,"#AD40D9"],[1,"#4F1C59"]]'


def build():
    (BASE / "maps").mkdir(exist_ok=True)
    for name in ("municipal_defendant_counts.html", "municipal_defendant_rates.html"):
        source = BASE.parent / "visuals" / name
        target = BASE / "maps" / name
        if not source.exists():
            if target.exists():
                continue
            raise FileNotFoundError(source)
        text = source.read_bytes().decode("latin1")
        position = text.rfind("Plotly.newPlot")
        if position < 0:
            raise ValueError(f"Plotly map not found in {source}")
        prefix, plot = text[:position], text[position:]
        plot, count = re.subn(r'"colorscale":\[\[0\.0,.*?\]\]', SCALE, plot)
        if not count:
            raise ValueError(f"Color scale not found in {source}")
        plot = plot.replace('"font":{"color":"#2a3f5f"}', '"font":{"color":"#4F1C59"}')
        plot = plot.replace('"plot_bgcolor":"#E5ECF6"', '"plot_bgcolor":"#f7f5f8"')
        target.write_bytes((prefix + plot).encode("latin1"))
        print("Themed", target)


if __name__ == "__main__":
    build()
