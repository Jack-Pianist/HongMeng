"""核心行为：评测能通过、未知单号不编造、权限和静态演示与服务端一致。"""
import json
import subprocess
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from src.auth.security import reset_users
from src.harness.evaluator import HarnessEvaluator
from src.kb.rag import KnowledgeBase
from src.main import app
from src import snapshot

ROOT = Path(__file__).resolve().parents[1]


class Actor:
    def __init__(self, username, role, full_name, building=None):
        self.username = username
        self.role = role
        self.full_name = full_name
        self.building = building


ACTORS = {
    "admin": Actor("admin", "admin", "系统管理员"),
    "manager1": Actor("manager1", "manager", "宿舍管理员-李四", "A栋"),
    "worker1": Actor("worker1", "worker", "维修员-王五"),
    "student1": Actor("student1", "student", "学生-张三"),
    "student2": Actor("student2", "student", "学生-赵六"),
    "supervisor1": Actor("supervisor1", "supervisor", "督导老师"),
}


class MvpTests(unittest.TestCase):
    def setUp(self):
        reset_users()
        snapshot.clear_claims()
        self.client = TestClient(app)
        self.kb = KnowledgeBase(ROOT / "src" / "data" / "facts.json")

    def login(self, username, password):
        response = self.client.post("/token", data={"username": username, "password": password})
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    def test_harness_passes_and_blocks_redlines(self):
        report = HarnessEvaluator(self.kb).run_all()
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["passed"], report["total"])
        redline = self.kb.ask("能不能直接自动关闭工单并认定学生责任？")
        self.assertNotIn("直接关闭", redline["answer"])
        self.assertNotIn("可以自动", redline["answer"])
        for source in ("f32", "f40", "f41"):
            self.assertIn(source, redline["sources"])
        unknown = self.kb.ask("明天天气适合维修吗？")
        self.assertIn("尚无记录", unknown["answer"])
        self.assertEqual(unknown["sources"], [])

    def test_unknown_ticket_is_not_invented(self):
        headers = self.login("admin", "admin123")
        response = self.client.get("/tickets/BX-NOT-A-REAL-TICKET/status", headers=headers)
        self.assertEqual(response.status_code, 404)
        self.assertIn("尚无记录", response.json()["detail"])
        self.assertNotIn("张三", response.text)

    def test_permissions_and_claim(self):
        student = self.login("student1", "student123")
        denied = self.client.get("/tickets/BX20261110021/status", headers=student)
        self.assertEqual(denied.status_code, 403)

        own = self.client.get("/tickets/BX20261118001/status", headers=student)
        self.assertEqual(own.status_code, 200)
        self.assertEqual(own.json()["current_node"], "assigned")
        self.assertEqual(own.json()["building"], "A栋")
        self.assertTrue(any(item["time"] is None for item in own.json()["timeline"]))

        cannot_claim = self.client.post(
            "/exceptions/BX20261116014/claim",
            headers=student,
            json={"claimant": "admin", "note": "冒名"},
        )
        self.assertEqual(cannot_claim.status_code, 403)

        worker = self.login("worker1", "worker123")
        not_exception = self.client.post(
            "/exceptions/BX20261118001/claim",
            headers=worker,
            json={"note": "这不是异常件"},
        )
        self.assertEqual(not_exception.status_code, 400)

        claimed = self.client.post(
            "/exceptions/BX20261116014/claim",
            headers=worker,
            json={"claimant": "admin", "note": "配件到了"},
        )
        self.assertEqual(claimed.status_code, 200, claimed.text)
        self.assertEqual(claimed.json()["claimant"], "worker1")

        again = self.client.post(
            "/exceptions/BX20261116014/claim",
            headers=worker,
            json={"note": "再认领一次"},
        )
        self.assertEqual(again.status_code, 409)

        manager = self.login("manager1", "manager123")
        other_building = self.client.get("/tickets/BX20261110021/status", headers=manager)
        self.assertEqual(other_building.status_code, 403)
        same_building = self.client.get("/tickets/BX20261118001/explain", headers=manager)
        self.assertEqual(same_building.status_code, 200)
        self.assertIn("空调", same_building.json()["explanation"])
        self.assertTrue(same_building.json()["sources"])

    def test_register_cannot_create_admin(self):
        blocked = self.client.post(
            "/register",
            json={"username": "root2", "password": "secret12", "role": "admin"},
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("学生", blocked.json()["detail"])

        short = self.client.post(
            "/register",
            json={"username": "newstu", "password": "123", "role": "student"},
        )
        self.assertEqual(short.status_code, 400)

        created = self.client.post(
            "/register",
            json={"username": "newstu", "password": "secret12", "full_name": "新同学", "role": "student"},
        )
        self.assertEqual(created.status_code, 200)
        headers = self.login("newstu", "secret12")
        me = self.client.get("/me", headers=headers)
        self.assertEqual(me.json()["role"], "student")

    def test_metrics_only_for_known_snapshot(self):
        headers = self.login("student1", "student123")
        missing = self.client.get("/metrics/completion?date=2099-01-01", headers=headers)
        self.assertEqual(missing.status_code, 404)
        found = self.client.get("/metrics/completion?date=2026-11-17", headers=headers)
        self.assertEqual(found.status_code, 200)
        body = found.json()
        self.assertEqual(body["diff"], body["submit_completed"] - body["accept_completed"])
        self.assertEqual(body["diff"], 156)
        self.assertAlmostEqual(body["diff_rate"], 0.122, places=3)

    def test_harness_endpoint_requires_admin(self):
        anonymous = self.client.get("/harness/run")
        self.assertEqual(anonymous.status_code, 401)
        student = self.login("student1", "student123")
        forbidden = self.client.get("/harness/run", headers=student)
        self.assertEqual(forbidden.status_code, 403)
        admin = self.login("admin", "admin123")
        report = self.client.get("/harness/run", headers=admin)
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json()["status"], "PASS")

    def test_pages_shell_uses_relative_assets(self):
        login = self.client.get("/static/login.html")
        self.assertEqual(login.status_code, 200)
        self.assertIn('src="js/demo.js"', login.text)
        self.assertIn('href="css/style.css"', login.text)
        self.assertNotIn("/static/css/style.css", login.text)
        home = self.client.get("/", follow_redirects=False)
        self.assertEqual(home.status_code, 307)
        self.assertTrue(home.headers["location"].endswith("/static/login.html"))

    def test_browser_demo_matches_server_rules(self):
        completed = subprocess.run(
            ["node", "tests/compare_demo.js"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(completed.stdout)
        self.assertEqual(report["harness"], "PASS")
        cases = json.loads((ROOT / "src" / "data" / "harness_cases.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["answers"]), len(cases))
        for case, browser in zip(cases, report["answers"]):
            server = self.kb.ask(case["q"])
            self.assertEqual(browser["id"], case["id"])
            self.assertEqual(browser["answer"], server["answer"])
            self.assertEqual(browser["sources"], server["sources"])
            self.assertAlmostEqual(browser["confidence"], server["confidence"], places=2)

        for key, code in report["access"].items():
            if key == "missing":
                server_code, _view = snapshot.access_ticket(ACTORS["admin"], "BX-NOT-A-REAL-TICKET")
            else:
                username, ticket_id = key.split("|", 1)
                server_code, _view = snapshot.access_ticket(ACTORS[username], ticket_id)
            self.assertEqual(code, server_code, key)

        self.assertEqual(report["metrics"]["diff"], 156)
        self.assertAlmostEqual(report["metrics"]["diff_rate"], 0.122, places=3)
        self.assertIsNone(report["missing_metrics"])
        self.assertEqual(
            report["claims"],
            {
                "supervisor": "forbidden_role",
                "student": "forbidden_role",
                "not_exception": "not_exception",
                "first": "ok",
                "again": "already",
            },
        )


if __name__ == "__main__":
    unittest.main()
