"""The portable build must carry every file the app reads from its own package."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_every_folder_of_pictures_and_data_is_in_the_portable_build():
    spec = (ROOT / "packaging" / "flow_local.spec").read_text(encoding="utf-8")
    src = ROOT / "src"
    folders = {
        p.parent.relative_to(src).as_posix()
        for p in (src / "flow").rglob("*")
        if p.is_file() and p.suffix not in (".py", ".pyc")
    }
    missing = [f for f in sorted(folders) if f'"{f}"' not in spec]
    assert not missing, f"add these to datas in packaging/flow_local.spec: {missing}"
