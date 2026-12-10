"""Stock catalog and botanical references used in the buyer's intake rehearsal."""
from pathlib import Path
import json

from domain import catalog_order, lexicon, lookup, manifests, proofs


def read(name):
    return json.loads((Path(__file__).parents[1] / "fixtures" / name).read_text(encoding="utf-8"))


def seed(conn):
    nursery=read("ace-plant-registry.json")["taxa"]
    written=read("reviewed-plant-labels.json")["proofs"]
    conn.executemany("INSERT OR IGNORE INTO nursery_taxa VALUES (?,?,?,?,?,?,?)",nursery)
    conn.executemany(
        "INSERT OR IGNORE INTO taxon_changes VALUES (?,?,?,?,?,?,?)",
        ((code,revision,scientific,family,state,"admin",changed) for code,scientific,_,family,state,revision,changed in nursery),
    )
    conn.executemany("INSERT OR IGNORE INTO translation_proofs VALUES (?,?,?,?,?,?,?,?,?)",written)
    conn.executemany(
        "INSERT OR IGNORE INTO proof_decisions VALUES (?,?,?,?,?)",
        ((row[0],row[8],row[7],1799999991,"Imported adjudication of catalog evidence") for row in written),
    )
    catalog = catalog_order.install_catalog(conn)
    if not conn.execute("SELECT 1 FROM language_editions").fetchone():
        built=lexicon.build(conn,{"at":1799999992},"operator")
        lexicon.promote(conn,{"version":built["version"],"at":1799999992},"admin")
    return {"taxa":len(nursery),"proofs":len(written),"catalog_sources":catalog["sources"]}



def demo(conn):
    clock=1_800_000_000
    query={"query":"Árce japonés","locale":"es","target":"ja","at":clock}
    before=lookup.identify(conn,query,"viewer")
    selected=before["items"][0]
    request={"sheet":"INTAKE-51","target":"ja","at":clock}
    manifests.begin(conn,request,"operator")
    manifest=manifests.attach(conn,{**request,"taxon":selected["taxon"],
                                   "proof":selected["translated"][0]["proof"],"units":24},"operator")
    withdrawn=proofs.decide(conn,{
        "proof":"JA-001","expected":2,"stance":"withdrawn",
        "at":clock+1,"explanation":"The specimen ledger is under correction",
    },"admin")
    recheck=manifests.view(conn,request,"operator")
    later=lookup.identify(conn,{**query,"at":clock+2},"viewer")
    return {"lookup":before,"worksheet":manifest,"withdrawn":withdrawn,"rechecked":recheck,"after":later}
