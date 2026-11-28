import tempfile
import unittest
from pathlib import Path

from neel_core.project_memory import ProjectMemoryError, ProjectMemoryStore


class ProjectMemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ProjectMemoryStore(Path(self.tmp.name) / "memory.sqlite3", clock=lambda: 1_800_000_000)
        self.store.create_project("owner-a", "project-a")
        self.store.create_project("owner-a", "project-b")
        self.store.create_project("owner-b", "project-c")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, **kwargs):
        values = dict(
            owner_id="owner-a", project_id="project-a",
            kind="project_fact", key="building.floors", value=5,
            source_type="user_confirmed", unit="floor",
        )
        values.update(kwargs)
        return self.store.add_record(**values)

    def test_project_memory_secures_database_parent_directory(self):
        private_dir = Path(self.tmp.name) / "loose-memory"
        private_dir.mkdir()
        private_dir.chmod(0o755)
        store = ProjectMemoryStore(private_dir / "memory.sqlite3")
        self.assertEqual(private_dir.stat().st_mode & 0o777, 0o700)
        self.assertEqual(store.path.stat().st_mode & 0o777, 0o600)

    def test_project_metadata_create_update_and_owner_scope(self):
        created = self.store.create_project(
            "owner-a", "metadata-project",
            name="ساختمان مسکونی", kind="residential",
            description="سه طبقه", status="active",
        )
        self.assertEqual(created["name"], "ساختمان مسکونی")
        self.assertEqual(created["kind"], "residential")
        self.assertEqual(created["description"], "سه طبقه")
        updated = self.store.update_project_metadata(
            "owner-a", "metadata-project",
            name="ساختمان اداری", kind="commercial",
            description="چهار طبقه", status="archived",
        )
        self.assertEqual(updated["name"], "ساختمان اداری")
        self.assertEqual(updated["status"], "archived")
        with self.assertRaises(ProjectMemoryError):
            self.store.update_project_metadata(
                "owner-b", "metadata-project",
                name="دسترسی غیرمجاز", kind="other",
                description="", status="active",
            )

    def test_project_metadata_validation_rejects_invalid_values(self):
        for values in (
            {"name": "", "kind": "other", "description": "", "status": "active"},
            {"name": "x", "kind": "unknown", "description": "", "status": "active"},
            {"name": "x", "kind": "other", "description": "", "status": "deleted"},
            {"name": "x", "kind": "other", "description": "bad" + chr(0) + "value", "status": "active"},
        ):
            with self.subTest(values=values):
                with self.assertRaises(ProjectMemoryError):
                    self.store.create_project("owner-a", "invalid-" + str(len(values)) + str(list(values)[0]), **values)

    def test_legacy_project_table_migrates_without_losing_rows(self):
        import sqlite3
        path = Path(self.tmp.name) / "legacy-projects.sqlite3"
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE projects(
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                created_at INTEGER NOT NULL, PRIMARY KEY(owner_id,project_id),
                UNIQUE(project_id)
            )""")
            db.execute("INSERT INTO projects VALUES(?,?,?)", ("owner-a", "legacy-project", 1234))
        migrated = ProjectMemoryStore(path, clock=lambda: 1800000000)
        row = migrated.get_project("owner-a", "legacy-project")
        self.assertEqual(row["name"], "legacy-project")
        self.assertEqual(row["kind"], "other")
        self.assertEqual(row["status"], "active")
        self.assertEqual(row["created_at"], 1234)
        self.assertEqual(row["updated_at"], 1234)

    def test_owner_confirmed_fact_is_confirmed_and_provenanced(self):
        row = self.add(source_ref="meeting-2026-01")
        self.assertEqual(row["status"], "confirmed")
        self.assertEqual(row["source_type"], "user_confirmed")
        self.assertEqual(row["unit"], "floor")

    def test_model_inference_defaults_to_proposed(self):
        row = self.add(source_type="model_inferred")
        self.assertEqual(row["status"], "proposed")

    def test_model_inference_cannot_be_confirmed_at_insert_or_update(self):
        with self.assertRaises(ProjectMemoryError):
            self.add(source_type="model_inferred", status="confirmed")
        row = self.add(source_type="model_inferred")
        with self.assertRaises(ProjectMemoryError):
            self.store.set_status("owner-a", "project-a", row["record_id"], "confirmed")

    def test_project_scope_prevents_cross_project_read(self):
        row = self.add()
        with self.assertRaises(ProjectMemoryError):
            self.store.get_record("owner-a", "project-b", row["record_id"])

    def test_owner_scope_prevents_cross_owner_read(self):
        row = self.add()
        with self.assertRaises(ProjectMemoryError):
            self.store.get_record("owner-b", "project-c", row["record_id"])

    def test_cross_owner_project_creation_collision_rejected(self):
        with self.assertRaises(ProjectMemoryError):
            self.store.create_project("owner-b", "project-a")

    def test_records_are_not_visible_in_other_project_search(self):
        self.add()
        self.assertEqual(self.store.search("owner-a", "project-b", "floors"), [])

    def test_search_returns_matching_project_record(self):
        self.add()
        rows = self.store.search("owner-a", "project-a", "floors")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["value"], 5)

    def test_disputed_and_superseded_records_remain_distinguishable(self):
        first = self.add(value=5, status="disputed")
        second = self.add(value=6, status="proposed")
        self.store.set_status("owner-a", "project-a", second["record_id"], "superseded")
        rows = self.store.list_records("owner-a", "project-a", statuses=("disputed", "superseded"))
        self.assertEqual({r["status"] for r in rows}, {"disputed", "superseded"})
        self.assertNotEqual(first["record_id"], second["record_id"])

    def test_delete_project_cascades_only_with_owner_scope(self):
        self.add()
        self.assertFalse(self.store.delete_project("owner-b", "project-a"))
        self.assertTrue(self.store.delete_project("owner-a", "project-a"))
        self.assertEqual(self.store.list_records("owner-a", "project-a"), [])

    def test_invalid_source_kind_and_status_rejected(self):
        with self.assertRaises(ProjectMemoryError):
            self.add(source_type="guess")
        with self.assertRaises(ProjectMemoryError):
            self.add(kind="unknown")
        with self.assertRaises(ProjectMemoryError):
            self.add(status="magic")

    def test_non_json_value_and_oversized_value_rejected(self):
        with self.assertRaises(ProjectMemoryError):
            self.add(value=object())
        with self.assertRaises(ProjectMemoryError):
            self.add(value="x" * 70000)

    def test_record_limit_and_status_validation(self):
        with self.assertRaises(ProjectMemoryError):
            self.store.list_records("owner-a", "project-a", limit=501)
        with self.assertRaises(ProjectMemoryError):
            self.store.list_records("owner-a", "project-a", statuses=("all",))


    def test_measured_value_stays_proposed_until_user_confirmation(self):
        row = self.add(source_type="measured")
        self.assertEqual(row["status"], "proposed")
        with self.assertRaises(ProjectMemoryError):
            self.store.set_status("owner-a", "project-a", row["record_id"], "confirmed")

    def test_document_extracted_value_cannot_be_confirmed_without_owner_confirmation(self):
        row = self.add(source_type="document_extracted")
        with self.assertRaises(ProjectMemoryError):
            self.store.set_status("owner-a", "project-a", row["record_id"], "confirmed")

    def test_search_escapes_sql_wildcard_characters(self):
        self.add(key="building.percent", value="100% complete")
        self.assertEqual(self.store.search("owner-a", "project-a", "_"), [])
        self.assertEqual(len(self.store.search("owner-a", "project-a", "100%")), 1)


    def test_unhashable_manifest_fields_are_rejected_as_domain_errors(self):
        for kwargs in (
            {"kind": []},
            {"source_type": []},
            {"status": []},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ProjectMemoryError):
                    self.add(**kwargs)

    def test_unhashable_status_filter_is_rejected(self):
        with self.assertRaises(ProjectMemoryError):
            self.store.list_records("owner-a", "project-a", statuses=([],))


if __name__ == "__main__":
    unittest.main()
