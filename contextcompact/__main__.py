"""Pack expressly selected source files, without executing code or using a network."""
import argparse
from pathlib import Path
from . import parse_file_content, compile_context_output

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="+")
    p.add_argument("--query",default="")
    p.add_argument("--format",choices=["ir","toon","markdown","json"],default="ir")
    p.add_argument("--lang",choices=["en","vi","auto"],default="en")
    p.add_argument("--root",default=".")
    a=p.parse_args()
    root=Path(a.root).resolve()
    spans=[]
    files=[]
    for name in a.files:
        path=(root/name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            p.error("File must be within root")
        rel=path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts) or path.suffix.lower() in {".pem",".key",".pfx",".p12",".env",".db",".sqlite",".jsonl"}:
            p.error("Hidden or sensitive file type excluded")
        if path.stat().st_size > 1_000_000:
            p.error("File exceeds 1 MB")
        try:
            content=path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            p.error("Only UTF-8 text files supported")
        parsed=parse_file_content(rel.as_posix(),content)
        files.append({"rel_path":rel.as_posix(),"kind":"code"})
        spans.extend(parsed.spans)
    print(compile_context_output(query=a.query,mode=a.format,files=files,spans=spans,output_lang=a.lang))
if __name__=="__main__":
    main()
