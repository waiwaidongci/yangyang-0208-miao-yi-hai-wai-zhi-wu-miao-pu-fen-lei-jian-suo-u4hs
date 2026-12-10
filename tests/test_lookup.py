"""Regression tests for lookup."""
from tests.desk import Desk


class LookupTests(Desk):
    def test_aligns_spanish_query_with_japanese_evidence(self):
        body={"query":"Árce japonés","locale":"es","target":"ja","at":1800000000}
        result=self.call("identify-plant",body)
        hit=result["items"][0]
        self.assertEqual(result["state"],"resolved")
        self.assertEqual(hit["scientific"],"Acer palmatum")
        self.assertEqual(hit["source"]["proof"],"ES-001")
        self.assertEqual(hit["translated"][0]["proof"],"JA-001")
        self.assertEqual(hit["translated"][0]["display"],"イロハモミジ")

    def test_degrades_homonym_even_with_limit_one(self):
        body={"query":"garden maple","locale":"en","limit":1,"at":1800000000}
        result=self.call("identify-plant",body)
        self.assertEqual(result["state"],"ambiguous")
        self.assertEqual(result["total"],2)
        self.assertEqual(len(result["items"]),1)
        self.assertNotEqual(result["items"][0]["score"],100)

    def test_does_not_search_unselected_input_language(self):
        body={"query":"arce japonés","locale":"en","target":"es"}
        result=self.call("identify-plant",body)
        self.assertEqual(result["state"],"unmatched")
        self.assertEqual(result["items"],[])
        self.assertEqual(result["locale"],"en")

    def test_remains_safe_for_exact_scientific_query(self):
        self.call("adjudicate-name",{"proof":"ES-001","expected":2,"stance":"withdrawn",
                  "explanation":"Wrong field label","at":1800000000},"admin")
        body={"query":"Acer palmatum","locale":"es","target":"es"}
        result=self.call("identify-plant",body)
        self.assertEqual(result["state"],"resolved")
        hit=result["items"][0]
        self.assertTrue(hit["scientific_match"])
        self.assertIsNone(hit["source"])
        self.assertEqual(hit["translated"],[])

    def test_degrades_when_input_is_only_punctuation(self):
        body={"query":"！！！","locale":"ja","target":"zh","at":1800000000}
        result=self.call("identify-plant",body)
        self.assertEqual(result["state"],"unreadable")
        self.assertEqual(result["total"],0)
        report=self.call("lookup-quality",{"locale":"ja","at":body["at"]},"operator")
        self.assertEqual(report["by_result"],{"unreadable":1})

    def test_offers_partial_name_as_confirmation_candidate(self):
        body={"query":"japonés","locale":"es","target":"zh"}
        result=self.call("identify-plant",body)
        self.assertEqual(result["state"],"needs_confirmation")
        self.assertFalse(result["items"][0]["exact"])
        self.assertEqual(result["items"][0]["translated"][0]["display"],"鸡爪槭")

    def test_lists_prefix_conflict_without_rejected_proof(self):
        body={"prefix":"gaRDE","locale":"en"}
        result=self.call("suggest-plant-alias",body)
        self.assertEqual(result["items"],[{"alias":"garden maple","ambiguous":True,"taxa":2}])
        self.call("adjudicate-name",{"proof":"EN-L","expected":2,"stance":"withdrawn",
                  "explanation":"Sunset sales name","at":1800000000},"admin")
        after=self.call("suggest-plant-alias",body)
        self.assertEqual(after["items"],[{"alias":"garden maple","ambiguous":False,"taxa":1}])

    def test_counts_stable_retry_once_per_search_clock(self):
        body={"query":"arce japonés","locale":"es","target":"ja","at":1800000000}
        first=self.call("identify-plant",body)
        again=self.call("identify-plant",body)
        self.assertEqual(first,again)
        stats=self.call("lookup-quality",{"locale":"es","at":body["at"]},"operator")
        self.assertEqual(stats["total"],1)
        self.assertEqual(stats["by_result"],{"resolved":1})

    def test_requires_recompilation_for_revised_taxonomic_assignment(self):
        clock=1800000000
        question={"query":"arce japonés","locale":"es","target":"ja","at":clock}
        first=self.call("identify-plant",question)
        self.assertEqual(first["items"][0]["scientific"],"Acer palmatum")
        revision=self.call("revise-taxon",{
            "code":"AC-001","expected":1,"scientific":"Acer palmatum var. amoenum",
            "at":clock+1,
        },"admin")
        self.assertEqual(revision["revision"],2)
        stale=self.call("identify-plant",{**question,"at":clock+2})
        self.assertEqual(stale["state"],"unmatched")
        canonical=self.call("identify-plant",{
            **question,"query":revision["scientific"],"at":clock+2,
        })
        self.assertEqual(canonical["state"],"resolved")
        self.assertEqual(canonical["items"][0]["translated"],[])
        draft=self.call("compile-lexicon",{"at":clock+3},"operator")
        published=self.call("sign-lexicon",{"version":draft["version"],"at":clock+4},"admin")
        latest=self.call("identify-plant",{**question,"at":clock+5})
        self.assertEqual(latest["edition"],published["version"])
        self.assertEqual(latest["items"][0]["scientific"],revision["scientific"])
        self.assertEqual(latest["items"][0]["taxon_revision"],revision["revision"])
        self.assertEqual(latest["items"][0]["translated"][0]["proof"],"JA-001")
        self.assertEqual(latest["items"][0]["source"]["proof"],"ES-001")
        self.assertEqual(latest["state"],"resolved")
