"""Resolve name lookup through a canonical taxon and attach target-language evidence."""
from collections import defaultdict
from hashlib import sha256

from domain import lexicon,proofs
from domain.fields import integer,one_of,stamp,text


def add_candidates(conn,version,locale,needle):
    candidates=defaultdict(list)
    for alias in lexicon.resolve_rows(conn,version,locale):
        key=alias["normalized"]
        overlap=set(needle.split()) & set(key.split())
        is_exact=key==needle
        if not is_exact and (not overlap or len(overlap)<len(needle.split())):
            continue
        score=(16 if is_exact else 4)+proofs.strength(alias)
        candidates[alias["taxon"]].append((score,dict(alias),is_exact))
    return candidates


def shape_proof(row):
    return {
        "proof":row["proof"],
        "display":row["display"],
        "reference":row["reference"],
        "revision":row["revision"],
        "kind":row["source_kind"],
    }


def shape_candidates(conn,version,target,candidates,canonical):
    mapped=defaultdict(list)
    for row in lexicon.resolve_rows(conn,version,target):
        mapped[row["taxon"]].append(shape_proof(row))
    output=[]
    for taxon,entries in candidates.items():
        score,row,exact=max(entries,key=lambda entry:(entry[0],entry[1].get("proof","")))
        targets=mapped[taxon]
        targets.sort(key=lambda item:(-proofs.SOURCE_WEIGHTS[item["kind"]],item["proof"]))
        seen=set()
        translations=[]
        for item in targets:
            key=proofs.normalize(item["display"],target)
            if key not in seen:
                translations.append(item)
                seen.add(key)
        output.append({
            "taxon":taxon,"scientific":row["scientific"],"taxon_revision":row["taxon_rev"],
            "family":row["family"],"score":score,"exact":exact,"scientific_match":canonical==taxon,
            "source":shape_proof(row) if "proof" in row else None,
            "translated":translations[:5],
        })
    return sorted(output,key=lambda row:(-row["score"],row["scientific"],row["taxon"]))


def classify(candidates,needle):
    if not needle:
        return "unreadable"
    if not candidates:
        return "unmatched"
    if candidates[0]["scientific_match"]:
        return "resolved"
    if sum(row["exact"] for row in candidates)>1:
        return "ambiguous"
    if candidates[0]["exact"]:
        return "resolved"
    return "needs_confirmation"


def identify(conn,body,role):
    query=text(body,"query",maximum=100)
    locale=one_of(body,"locale",proofs.LOCALES)
    target=one_of(body,"target",proofs.LOCALES,default=locale)
    clock=stamp(body)
    limit=integer(body,"limit",minimum=1,maximum=20,default=8)
    version=lexicon.active(conn)
    needle=proofs.normalize(query,locale)
    options=add_candidates(conn,version,locale,needle) if needle and version else {}
    canonical=None
    clean=" ".join(query.split())
    taxon=conn.execute(
        """SELECT code AS taxon,scientific,revision AS taxon_rev,family FROM nursery_taxa
        WHERE scientific=? COLLATE NOCASE AND state='active'""",
        (clean,),
    ).fetchone()
    if taxon:
        canonical=taxon["taxon"]
        options[canonical]=[(100,dict(taxon),True)]
    ranked=shape_candidates(conn,version,target,options,canonical)
    result=classify(ranked,needle)
    fingerprint=repr((locale,target,needle,clock,version))
    token=sha256(fingerprint.encode()).hexdigest()[:24]
    conn.execute(
        """INSERT INTO identification_queries VALUES (?,?,?,?,?,?)
        ON CONFLICT(query_token) DO UPDATE SET result=excluded.result""",
        (token,clock,locale,target,version,result),
    )
    return {"query_token":token,"state":result,"edition":version,"locale":locale,
            "target":target,"as_of":clock,"items":ranked[:limit],"total":len(ranked)}


def telemetry(conn,body,role):
    locale=one_of(body,"locale",proofs.LOCALES)
    clock=stamp(body)
    days=integer(body,"days",minimum=1,maximum=30,default=1)
    rows=conn.execute(
        """SELECT result,count(*) AS queries FROM identification_queries
        WHERE locale=? AND requested>? AND requested<=? GROUP BY result ORDER BY result""",
        (locale,clock-days*86400,clock),
    )
    values={row["result"]:row["queries"] for row in rows}
    return {"locale":locale,"as_of":clock,"days":days,"total":sum(values.values()),"by_result":values}


def related(conn,body,role):
    locale=one_of(body,"locale",proofs.LOCALES)
    prefix=proofs.normalize(text(body,"prefix",maximum=50),locale)
    if not prefix:
        return {"locale":locale,"items":[]}
    options=defaultdict(set)
    for row in lexicon.resolve_rows(conn,lexicon.active(conn),locale):
        if row["normalized"].startswith(prefix):
            options[row["normalized"]].add(row["taxon"])
    return {"locale":locale,"items":[
        {"alias":key,"ambiguous":len(options[key])>1,"taxa":len(options[key])}
        for key in sorted(options)[:15]
    ]}
