from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from statistics import median
from src.spotlight_search import SearchEngine, IndexItem, ItemType

with TemporaryDirectory() as folder:
    engine = SearchEngine(data_dir=Path(folder), start_background=False)
    try:
        engine.storage.upsert_items([
            IndexItem(str(i), ItemType.FILE, f"report{i}.txt", "Docs", f"Docs/report{i}.txt")
            for i in range(5000)
        ])
        times = []
        for i in range(100):
            start = perf_counter()
            hits = engine.search(f"report{1000+i}")
            times.append(1000 * (perf_counter() - start))
            assert hits.files and hits.files[0].item.item_id == str(1000+i)
        print(f"Median {median(times):.2f} ms, p95 {sorted(times)[94]:.2f} ms")
    finally:
        engine.stop()
