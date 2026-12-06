"""Protect persisted execution results across duplicate calls and post-commit faults."""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import complete_local_rerun as executor


class LocalExecutorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.source=self.root/"source"
        (self.source/"app").mkdir(parents=True)
        (self.source/"knowledge").mkdir()
        (self.source/"eval/dataset").mkdir(parents=True)
        (self.source/"eval/dataset/rag_eval.jsonl").write_text("{}")
        self.reference=self.root/"reference.json"
        self.reference.write_text("{}")
        (self.root/"receipt.json").write_text(json.dumps({
            "status":"SUCCESS","result":{"operation_id":"op-1","job_id":"job-1"}
        }))
        with closing(sqlite3.connect(self.root/"executor.sqlite")) as connection,connection:
            connection.execute("CREATE TABLE jobs (operation_id TEXT PRIMARY KEY,job_id TEXT)")
            connection.execute("INSERT INTO jobs VALUES ('op-1','job-1')")

    def run_job(self):
        return executor.run_job(self.root,self.source,self.reference)

    def test_duplicate_execution_reuses_result_and_rejects_changed_input(self):
        with patch.object(executor,"capture",new_callable=AsyncMock,return_value={"evidence":"result"}) as capture:
            result=self.run_job()
            self.assertEqual(self.run_job(),result)
            self.assertEqual(capture.await_count,1)
            self.reference.write_text('{"changed":true}')
            with self.assertRaisesRegex(ValueError,"different execution inputs"):
                self.run_job()
            self.assertEqual(capture.await_count,1)

    def test_post_commit_event_failure_keeps_successful_result(self):
        original=executor.event
        def event(directory,name):
            if name=="evaluation_completed":
                raise OSError("simulated event-write failure")
            original(directory,name)
        with patch.object(executor,"capture",new_callable=AsyncMock,return_value={"evidence":"result"}) as capture:
            with patch.object(executor,"event",side_effect=event):
                with self.assertRaises(OSError):
                    self.run_job()
            result=self.run_job()
            self.assertEqual(result["status"],"SUCCEEDED")
            self.assertEqual(capture.await_count,1)

    def test_active_execution_lock_blocks_duplicate_work(self):
        with executor.execution_lock(self.root):
            with patch.object(executor,"capture",new_callable=AsyncMock) as capture:
                with self.assertRaisesRegex(ValueError,"still holds"):
                    self.run_job()
                capture.assert_not_awaited()

    def test_legacy_running_record_requires_review(self):
        with patch.object(executor,"capture",new_callable=AsyncMock,return_value={"evidence":"result"}):
            self.run_job()
        with closing(sqlite3.connect(self.root/"executor.sqlite")) as connection,connection:
            connection.execute("UPDATE executions SET status='RUNNING',result_json=NULL,replay_policy='REVIEW'")
        with patch.object(executor,"capture",new_callable=AsyncMock) as capture:
            with self.assertRaisesRegex(ValueError,"requires review: RUNNING"):
                self.run_job()
            capture.assert_not_awaited()

    def test_failed_execution_requires_review_before_retry(self):
        with patch.object(executor,"capture",new_callable=AsyncMock,side_effect=ValueError("invalid reference")) as capture:
            with self.assertRaises(ValueError):
                self.run_job()
            with self.assertRaisesRegex(ValueError,"requires review: FAILED"):
                self.run_job()
            self.assertEqual(capture.await_count,1)


if __name__=="__main__":
    unittest.main()
