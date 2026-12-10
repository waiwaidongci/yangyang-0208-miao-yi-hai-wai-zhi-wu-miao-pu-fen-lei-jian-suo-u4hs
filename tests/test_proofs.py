"""Regression tests for proofs."""
from tests.desk import Desk


class ProofsTests(Desk):
    def test_folds_accented_spanish_synonym(self):
        query={"locale":"es","alias":"  ÁRCE    JAPONÉS "}
        result=self.call("alias-collision",query,"operator")
        self.assertEqual(result["normalized"],"arce japones")
        self.assertEqual(result["approved_taxa"],["AC-001"])
        self.assertFalse(result["ambiguous"])
        self.assertEqual(result["proofs"][0]["proof"],"ES-001")

    def test_rejects_unreviewable_punctuation_label(self):
        body={"proof":"NEW","taxon":"AC-001","locale":"es","alias":"!!!","reference":"folio B","source_kind":"catalogue"}
        self.rejects("empty_alias","file-name-proof",body,"operator",400)
        queue=self.call("translation-review",{"locale":"es"},"operator")
        self.assertEqual(queue["pending"],[])

    def test_rejects_weak_trade_label_approval(self):
        body={"proof":"GROW-1","taxon":"AC-001","locale":"en","alias":"silk maple",
              "reference":"grower poster A-18","source_kind":"grower"}
        self.call("file-name-proof",body,"operator")
        change={"proof":"GROW-1","stance":"approved","expected":1,"explanation":"Translated by grower","at":1800000000}
        self.rejects("weak_source","adjudicate-name",change,"admin")
        result=self.call("translation-review",{"locale":"en"},"operator")
        self.assertEqual([row["proof"] for row in result["pending"]],["GROW-1"])
        self.assertEqual(result["pending"][0]["weight"],1)

    def test_withdraws_approved_proof_with_history(self):
        request={"proof":"ES-001","stance":"withdrawn","expected":2,"explanation":"Wrong provenance label","at":1800000000}
        revoked=self.call("adjudicate-name",request,"admin")
        self.assertEqual(revoked["stance"],"withdrawn")
        self.assertEqual(revoked["revision"],3)
        self.assertEqual(revoked["decisions"][0]["explanation"],"Wrong provenance label")
        state=self.call("alias-collision",{"locale":"es","alias":"arce japonés"},"operator")
        self.assertEqual(state["approved_taxa"],[])

    def test_reports_homonym_candidates_for_reviewer(self):
        result=self.call("alias-collision",{"locale":"en","alias":"garden maple"},"operator")
        self.assertTrue(result["ambiguous"])
        self.assertEqual(result["approved_taxa"],["AC-001","AC-002"])
        self.assertEqual({row["scientific"] for row in result["proofs"]},{"Acer palmatum","Acer japonicum"})

    def test_rejects_reapproval_after_withdrawal(self):
        base={"proof":"ES-001","at":1800000000,"explanation":"Archived specimen reference"}
        self.call("adjudicate-name",{**base,"stance":"withdrawn","expected":2},"admin")
        self.rejects("proof_final","adjudicate-name",{**base,"stance":"approved","expected":3},"admin")
        proof=self.call("name-proof-history",{"proof":"ES-001"},"operator")
        self.assertEqual(proof["revision"],3)
        self.assertEqual(proof["stance"],"withdrawn")

    def test_rejects_approval_by_intake_operator(self):
        body={"proof":"ES-001","stance":"withdrawn","expected":2,"explanation":"Changed label","at":1800000000}
        self.rejects("forbidden","adjudicate-name",body,"operator",403)
        self.assertEqual(self.call("name-proof-history",{"proof":"ES-001"},"operator")["stance"],"approved")

    def test_keeps_japanese_normalization_in_its_locale(self):
        query={"locale":"ja","alias":" イロハモミジ "}
        result=self.call("alias-collision",query,"operator")
        spanish=self.call("alias-collision",{**query,"locale":"es"},"operator")
        self.assertEqual(result["approved_taxa"],["AC-001"])
        self.assertEqual(result["normalized"],"イロハモミジ")
        self.assertEqual(spanish["approved_taxa"],[])

    def test_classifies_source_report_by_proof_state(self):
        file={"proof":"GROW-2","taxon":"AC-002","locale":"en","alias":"Long maple",
              "reference":"Trader insert","source_kind":"grower"}
        self.call("file-name-proof",file,"operator")
        data=self.call("translation-source-status",{"locale":"en","source_kind":"grower"},"operator")
        self.assertEqual(data["entries"],[
            {"stance":"proposed","proofs":1,"taxa":1,"active_taxa_rows":1},
            {"stance":"rejected","proofs":1,"taxa":1,"active_taxa_rows":1},
        ])
        self.assertEqual(data["source"],"grower")

    def test_separates_original_and_target_proof_locales(self):
        body={"taxon":"AC-001","locale":"ja"}
        japanese=self.call("taxon-proofs",body,"operator")
        spanish=self.call("taxon-proofs",{**body,"locale":"es"},"operator")
        self.assertEqual(japanese["locale"],"ja")
        self.assertEqual(japanese["revision"],1)
        self.assertEqual([(item["proof"],item["weight"]) for item in japanese["proofs"]],[("JA-001",4)])
        self.assertEqual([(item["proof"],item["weight"]) for item in spanish["proofs"]],[("ES-001",4)])
