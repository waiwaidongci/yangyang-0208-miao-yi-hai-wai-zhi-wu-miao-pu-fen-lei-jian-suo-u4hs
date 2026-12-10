"""Regression tests for lexicon."""
from tests.desk import Desk


class LexiconTests(Desk):
    def test_reads_signed_locale_coverage(self):
        current=self.call("lexicon-status",{})
        self.assertEqual(current["version"],1)
        self.assertEqual(current["stage"],"active")
        self.assertEqual([row["locale"] for row in current["coverage"]],["en","es","ja","zh"])
        self.assertEqual(current["stale"],0)

    def test_rejects_publish_if_a_proof_changes(self):
        draft=self.call("compile-lexicon",{"at":1800000000},"operator")
        self.call("adjudicate-name",{"proof":"ES-001","expected":2,"stance":"withdrawn",
                  "explanation":"Unverified label","at":1800000001},"admin")
        body={"version":draft["version"],"at":1800000002}
        self.rejects("stale_build","sign-lexicon",body,"admin")
        check=self.call("lexicon-status",{"version":draft["version"]})
        self.assertEqual(check["stale"],1)
        self.assertEqual(check["stage"],"draft")
        self.assertEqual(self.call("lexicon-status",{})["version"],1)

    def test_rejects_wrong_parent_after_other_signature(self):
        now={"at":1800000000}
        one=self.call("compile-lexicon",now,"operator")
        two=self.call("compile-lexicon",now,"operator")
        self.call("sign-lexicon",{**now,"version":one["version"]},"admin")
        self.rejects("parent_changed","sign-lexicon",{**now,"version":two["version"]},"admin")
        result=self.call("lexicon-status",{})
        self.assertEqual((result["version"],result["parent"]),(2,1))

    def test_reports_removed_translation_after_rebuild(self):
        self.call("adjudicate-name",{"proof":"ES-001","expected":2,"stance":"withdrawn",
                  "explanation":"Wrong entry","at":1800000000},"admin")
        draft=self.call("compile-lexicon",{"at":1800000001},"operator")
        diff=self.call("lexicon-delta",{"from_version":1,"to_version":draft["version"],"locale":"es"},"operator")
        self.assertEqual([item["proof"] for item in diff["removed"]],["ES-001"])
        self.assertEqual(diff["added"],[])
        self.assertEqual(diff["changed"],[])

    def test_rejects_timestamp_before_compile(self):
        draft=self.call("compile-lexicon",{"at":1800000010},"operator")
        self.rejects("release_clock","sign-lexicon",{"version":draft["version"],"at":1800000009},"admin")
        self.assertEqual(self.call("lexicon-status",{"version":draft["version"]})["stage"],"draft")

    def test_flags_taxon_revision_independently(self):
        self.call("revise-taxon",{"code":"AC-001","expected":1,"state":"hold","at":1800000000},"admin")
        status=self.call("lexicon-status",{})
        self.assertGreaterEqual(status["stale"],4)
        self.assertEqual(status["stage"],"active")
        current=self.call("identify-plant",{"query":"arce japonés","locale":"es"})
        self.assertEqual(current["state"],"unmatched")

    def test_rejects_operator_release_authority(self):
        draft=self.call("compile-lexicon",{"at":1800000000},"operator")
        payload={"version":draft["version"],"at":1800000001}
        self.rejects("forbidden","sign-lexicon",payload,"operator",403)
        self.assertEqual(self.call("lexicon-status",{"version":1})["stage"],"active")

    def test_creates_signed_successor_and_retires_old_pointer(self):
        request={"at":1800000000}
        draft=self.call("compile-lexicon",request,"operator")
        after=self.call("sign-lexicon",{**request,"version":draft["version"]},"admin")
        previous=self.call("lexicon-status",{"version":1})
        self.assertEqual(after["stage"],"active")
        self.assertEqual(after["released"],request["at"])
        self.assertEqual(previous["stage"],"superseded")
        self.assertEqual(after["coverage"],previous["coverage"])

    def test_explains_lexicon_revocation_and_registry_independently(self):
        clock=1800000000
        bad={"proof":"ES-001","expected":2,"stance":"withdrawn","explanation":"Provenance error","at":clock}
        self.call("adjudicate-name",bad,"admin")
        self.call("revise-taxon",{"code":"AC-002","expected":1,"state":"hold","at":clock},"admin")
        spanish=self.call("lexicon-diagnostics",{"locale":"es"},"operator")
        english=self.call("lexicon-diagnostics",{"locale":"en"},"operator")
        self.assertEqual(spanish["issues"],[{"proof":"ES-001","taxon":"AC-001","reason":"proof_changed"}])
        self.assertEqual({item["reason"] for item in english["issues"]},{"stock_state"})
        self.assertEqual({item["proof"] for item in english["issues"]},{"EN-R","EN-A"})
        self.assertEqual(english["version"],1)
