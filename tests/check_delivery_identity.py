"""Compare local delivery manifests through the same identity code used by the PWA."""
import argparse
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

APP = Path(__file__).resolve().parents[1] / "app"


def read(path):
    with ZipFile(path) as archive:
        return json.loads(archive.read("bank.json"))


def check(folder):
    written = next(folder.glob("소방*1680.zip"))
    groups = (
        ([written], list(folder.glob("문제은행-전권-*/*.zip")), 1680),
        (list(folder.glob("실기-연도별-*/*.zip")), list(folder.glob("실기-31*/*.zip")), 536),
    )
    source = """
const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
const run = code=>vm.runInThisContext(code);
for (const f of ["archive","taxonomy","identity","storage"]) run(fs.readFileSync(f+".js","utf8"));
const groups = JSON.parse(fs.readFileSync(0,"utf8"));
(async()=>{
 for(const [larger, smaller, expected] of groups){
  const values = [...larger,...smaller];
  for(const b of values) { checkBank(b); await verifyEdition(b); }
  const seen = new Set();
  for(const bank of smaller) {
   const covering = larger.filter(b=>coversBank(b,bank));
   assert.equal(covering.length,1,bank.title);
   for (const proof of questionIndex(bank).evidence.values()) {
    assert.equal(seen.has(proof),false,bank.title);
    seen.add(proof);
   }
  }
  assert.equal(seen.size,expected);
  assert.equal(catalogue(new Map(values.map(b=>[bankKey(b),b]))).visible.length,larger.length);
  console.log("PASS",seen.size,"unambiguous question pairs in",smaller.length,"sittings.");
 }
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    payload = [[list(map(read, big)), list(map(read, small)), target] for big, small, target in groups]
    subprocess.run(["node", "-e", source], cwd=APP, input=json.dumps(payload).encode(), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    check(parser.parse_args().delivery)
