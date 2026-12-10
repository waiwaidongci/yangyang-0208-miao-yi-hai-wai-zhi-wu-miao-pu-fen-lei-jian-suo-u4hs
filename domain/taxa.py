"""The nursery catalog distinguishes accepted plant entities from marketing names."""
import re

from domain.fields import found, integer, one_of, require, stamp, text


SCIENTIFIC = re.compile(r"[A-Z][a-z]{2,} [a-z][a-z-]{2,}(?: (?:subsp\.|var\.) [a-z][a-z-]{2,})?")


def parse_name(body):
    scientific=" ".join(text(body,"scientific",maximum=100).split())
    require(SCIENTIFIC.fullmatch(scientific),"Expected a botanical binomial or infraspecific form",code="invalid_binomial",status=400)
    return scientific,scientific.split()[0]


def load(conn,code):
    return found(
        conn.execute("SELECT * FROM nursery_taxa WHERE code=?",(code,)).fetchone(),
        "Unknown nursery taxon",
    )


def journal(conn,row,actor):
    conn.execute(
        "INSERT INTO taxon_changes VALUES (?,?,?,?,?,?,?)",
        (row["code"],row["revision"],row["scientific"],row["family"],row["state"],actor,row["changed"]),
    )


def create(conn,body,role):
    code=text(body,"code")
    scientific,genus=parse_name(body)
    family=text(body,"family")
    clock=stamp(body)
    require(family.endswith("aceae"),"Family must be an accepted botanical family label",code="family_format",status=400)
    conn.execute(
        "INSERT INTO nursery_taxa VALUES (?,?,?,?,'active',1,?)",
        (code,scientific,genus,family,clock),
    )
    fresh=load(conn,code)
    journal(conn,fresh,role)
    return dict(fresh)


def revise(conn,body,role):
    row=load(conn,text(body,"code"))
    clock=stamp(body)
    expected=integer(body,"expected",minimum=1)
    require(row["revision"]==expected,"Taxon revision has changed",code="taxon_revision")
    require(clock>=row["changed"],"Registry clock has moved",code="old_clock")
    require(row["state"]!="retired","A retired taxon identifier cannot be reused",code="retired_taxon")
    state=one_of(body,"state",("active","hold","retired"),default=row["state"])
    scientific,genus=parse_name({"scientific":body.get("scientific",row["scientific"])})
    family=text(body,"family",default=row["family"])
    require(family.endswith("aceae"),"Family must be a botanical family label",code="family_format",status=400)
    if (scientific,family,state)==(row["scientific"],row["family"],row["state"]):
        return dict(row)
    conn.execute(
        """UPDATE nursery_taxa SET scientific=?,genus=?,family=?,state=?,
        revision=revision+1,changed=? WHERE code=?""",
        (scientific,genus,family,state,clock,row["code"]),
    )
    revised=load(conn,row["code"])
    journal(conn,revised,role)
    return dict(revised)


def inspect(conn,body,role):
    row=load(conn,text(body,"code"))
    full=dict(row)
    full["orderable"]=row["state"]=="active"
    return full


def trace(conn,body,role):
    code=text(body,"code")
    chosen=inspect(conn,body,role)
    limit=integer(body,"limit",minimum=1,maximum=100,default=20)
    events=conn.execute(
        "SELECT * FROM taxon_changes WHERE code=? ORDER BY revision DESC LIMIT ?",
        (code,limit),
    )
    return {"current":chosen,"revisions":[dict(row) for row in events]}


def browse(conn,body,role):
    genus=text(body,"genus")
    limit=integer(body,"limit",minimum=1,maximum=100,default=20)
    state=one_of(body,"state",("any","active","hold","retired"),default="active")
    rows=conn.execute(
        """SELECT code,scientific,family,state,revision FROM nursery_taxa
        WHERE genus=? COLLATE NOCASE AND (?='any' OR state=?)
        ORDER BY scientific,code LIMIT ?""",
        (genus,state,state,limit),
    )
    return {"genus":genus,"state":state,"entries":[dict(row) for row in rows]}


def compare(conn,body,role):
    code=text(body,"code")
    older=integer(body,"from_revision",minimum=1)
    newer=integer(body,"to_revision",minimum=1)
    snapshots=[]
    for revision in (older,newer):
        row=found(
            conn.execute("SELECT * FROM taxon_changes WHERE code=? AND revision=?",(code,revision)).fetchone(),
            "Taxon revision not found",
        )
        snapshots.append(row)
    fields=("scientific","family","state")
    return {"taxon":code,"revisions":[older,newer],"changes":{
        field:[snapshots[0][field],snapshots[1][field]] for field in fields
        if snapshots[0][field]!=snapshots[1][field]
    }}



def impact(conn,body,role):
    item=load(conn,text(body,"code"))
    by_language=conn.execute(
        """SELECT locale,count(*) AS proofs,sum(stance='approved') AS approved
        FROM translation_proofs WHERE taxon=? GROUP BY locale ORDER BY locale""",
        (item["code"],),
    )
    sheets=conn.execute(
        """SELECT h.stage,count(*) AS sheets FROM identification_sheets h
        JOIN sheet_specimens s ON s.sheet=h.sheet WHERE s.taxon=?
        GROUP BY h.stage ORDER BY h.stage""",
        (item["code"],),
    )
    return {
        "taxon":item["code"],
        "revision":item["revision"],
        "state":item["state"],
        "languages":[dict(row) for row in by_language],
        "sheets":[dict(row) for row in sheets],
    }
