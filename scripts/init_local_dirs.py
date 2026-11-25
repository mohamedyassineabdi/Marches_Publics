from pathlib import Path
for name in ('raw/restricted','raw/public','processed','validated','manifests','schemas','rules','scripts','evaluation/local','infrastructure','tests','reports'):
    Path(name).mkdir(parents=True,exist_ok=True)
