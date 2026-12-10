"""A weak trade label can be studied without entering the approved vocabulary."""
import re
import unicodedata

from domain import taxa
from domain.fields import found, integer, one_of, require, stamp, text


LOCALES=("zh","en","es","ja")
SOURCE_WEIGHTS={"registry":4,"catalogue":2,"grower":1}
SEPARATORS=re.compile(r"[^\w]+",re.UNICODE)


def normalize(value,locale):
    value=unicodedata.normalize("NFKC",value).casefold().replace("_"," ")
    if locale in ("en","es"):
        value="".join(ch for ch in unicodedata.normalize("NFKD",value) if not unicodedata.combining(ch))
    return " ".join(SEPARATORS.sub(" ",value).split())


def load(conn,key):
    return found(
        conn.execute("SELECT * FROM translation_proofs WHERE proof=?",(key,)).fetchone(),
        "Translation evidence not found",
    )


def strength(item):
    return SOURCE_WEIGHTS[item["source_kind"]]


def propose(conn,body,role):
    key=text(body,"proof")
    taxon=taxa.load(conn,text(body,"taxon"))
    locale=one_of(body,"locale",LOCALES)
    alias=text(body,"alias",maximum=100)
    normalized=normalize(alias,locale)
    require(bool(normalized),"Alias contains no searchable characters",code="empty_alias",status=400)
    require(taxon["state"]!="retired","Cannot register evidence for a retired taxon",code="retired_taxon")
    reference=text(body,"reference")
    source=one_of(body,"source_kind",tuple(SOURCE_WEIGHTS))
    conn.execute(
        "INSERT INTO translation_proofs VALUES (?,?,?,?,?,?,?,'proposed',1)",
        (key,taxon["code"],locale,alias,normalized,reference,source),
    )
    return dict(load(conn,key))


def decide(conn,body,role):
    proof=load(conn,text(body,"proof"))
    stance=one_of(body,"stance",("approved","rejected","withdrawn"))
    require(proof["revision"]==integer(body,"expected",minimum=1),"Evidence already adjudicated",code="proof_revision")
    allowed={"proposed":("approved","rejected"),"approved":("withdrawn",)}
    require(stance in allowed.get(proof["stance"],()),"Illegal translation evidence transition",code="proof_final")
    require(stance!="approved" or strength(proof)>=2,"Grower label requires a stronger source",code="weak_source")
    decision=text(body,"explanation",maximum=360)
    revision=proof["revision"]+1
    conn.execute(
        "UPDATE translation_proofs SET stance=?,revision=? WHERE proof=?",
        (stance,revision,proof["proof"]),
    )
    conn.execute(
        "INSERT INTO proof_decisions VALUES (?,?,?,?,?)",
        (proof["proof"],revision,stance,stamp(body),decision),
    )
    return trace(conn,body,role)


def trace(conn,body,role):
    row=load(conn,text(body,"proof"))
    decisions=conn.execute(
        "SELECT * FROM proof_decisions WHERE proof=? ORDER BY revision DESC",
        (row["proof"],),
    )
    return {**dict(row),"weight":strength(row),"decisions":[dict(item) for item in decisions]}


def collision(conn,body,role):
    locale=one_of(body,"locale",LOCALES)
    name=normalize(text(body,"alias",maximum=100),locale)
    rows=conn.execute(
        """SELECT p.*,t.scientific,t.state FROM translation_proofs p
        JOIN nursery_taxa t ON t.code=p.taxon
        WHERE p.locale=? AND p.normalized=? ORDER BY p.taxon,p.proof""",
        (locale,name),
    )
    candidates=[dict(row) for row in rows]
    approved={item["taxon"] for item in candidates if item["stance"]=="approved" and item["state"]=="active"}
    return {
        "normalized":name,"locale":locale,
        "ambiguous":len(approved)>1,
        "approved_taxa":sorted(approved),
        "proofs":candidates,
    }


def review_queue(conn,body,role):
    locale=one_of(body,"locale",LOCALES)
    limit=integer(body,"limit",minimum=1,maximum=100,default=20)
    rows=conn.execute(
        """SELECT p.*,t.scientific FROM translation_proofs p JOIN nursery_taxa t ON t.code=p.taxon
        WHERE p.locale=? AND p.stance='proposed' ORDER BY p.normalized,p.proof LIMIT ?""",
        (locale,limit),
    )
    return {"locale":locale,"pending":[{**dict(row),"weight":strength(row)} for row in rows]}



def source_report(conn,body,role):
    locale=one_of(body,"locale",LOCALES)
    source=one_of(body,"source_kind",tuple(SOURCE_WEIGHTS))
    rows=conn.execute(
        """SELECT p.stance,count(*) AS proofs,count(DISTINCT taxon) AS taxa,
        sum(t.state='active') AS active_taxa_rows
        FROM translation_proofs p JOIN nursery_taxa t ON p.taxon=t.code
        WHERE p.locale=? AND p.source_kind=? GROUP BY p.stance ORDER BY p.stance""",
        (locale,source),
    )
    return {"locale":locale,"source":source,"entries":[dict(row) for row in rows]}


def evidence_for_taxon(conn,body,role):
    code=text(body,"taxon")
    taxon=taxa.load(conn,code)
    locale=one_of(body,"locale",LOCALES)
    records=conn.execute(
        """SELECT * FROM translation_proofs p WHERE taxon=? AND locale=?
        ORDER BY p.normalized,p.proof""",
        (code,locale),
    )
    return {
        "taxon":code,"locale":locale,"revision":taxon["revision"],
        "proofs":[{**dict(row),"weight":strength(row)} for row in records],
    }
