"""Write the README's static heatmap (docs/img/clean_hours_nsw.png).

Run after `bench export`: uv run python scripts/readme_image.py
Needs kaleido (dev dependency) and a local Chrome.
"""

from pathlib import Path

from cleanhours.viz import readme_heatmap_png

if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "docs" / "img" / "clean_hours_nsw.png"
    print(readme_heatmap_png(out))
