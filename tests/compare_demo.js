/**
 * 把浏览器演示引擎的检索、权限和认领结果打出来，供 Python 测试对照。
 */
const fs = require("fs");
const path = require("path");
const { createKnowledge, createHarness, createSnapshot } = require("../src/static/js/demo.js");

const dataDir = path.join(__dirname, "..", "src", "data");
function read(name) {
  return JSON.parse(fs.readFileSync(path.join(dataDir, name), "utf8"));
}

const facts = read("facts.json");
const retrieval = read("retrieval.json");
const cases = read("harness_cases.json");
const tickets = read("tickets.json");
const metrics = read("metrics.json");
const labels = read("labels.json");

const kb = createKnowledge(facts, retrieval);
const harness = createHarness(kb, cases);
const snap = createSnapshot(tickets, metrics, labels);

const users = {
  admin: { username: "admin", role: "admin", full_name: "系统管理员", building: null },
  manager1: { username: "manager1", role: "manager", full_name: "宿舍管理员-李四", building: "A栋" },
  worker1: { username: "worker1", role: "worker", full_name: "维修员-王五", building: null },
  student1: { username: "student1", role: "student", full_name: "学生-张三", building: null },
  student2: { username: "student2", role: "student", full_name: "学生-赵六", building: null },
  supervisor1: { username: "supervisor1", role: "supervisor", full_name: "督导老师", building: null },
};

const answers = cases.map(function (item) {
  const result = kb.ask(item.q);
  return {
    id: item.id,
    answer: result.answer,
    sources: result.sources,
    confidence: result.confidence,
  };
});

const accessPairs = [
  ["student1", "BX20261118001"],
  ["student1", "BX20261110021"],
  ["student2", "BX20261118001"],
  ["manager1", "BX20261118001"],
  ["manager1", "BX20261110021"],
  ["worker1", "BX20261116014"],
  ["worker1", "BX20261110021"],
  ["admin", "BX20261110021"],
  ["supervisor1", "BX20261110021"],
];

const access = {};
accessPairs.forEach(function (pair) {
  access[pair[0] + "|" + pair[1]] = snap.accessTicket(users[pair[0]], pair[1]).code;
});
access.missing = snap.accessTicket(users.admin, "BX-NOT-A-REAL-TICKET").code;

const week = snap.completionMetrics("2026-11-17");
const report = {
  harness: harness.runAll().status,
  answers: answers,
  access: access,
  metrics: week ? { diff: week.diff, diff_rate: week.diff_rate } : null,
  missing_metrics: snap.completionMetrics("2099-01-01"),
  claims: {
    supervisor: snap.claimException(users.supervisor1, "BX20261116014", "").code,
    student: snap.claimException(users.student1, "BX20261116014", "").code,
    not_exception: snap.claimException(users.worker1, "BX20261118001", "").code,
    first: snap.claimException(users.worker1, "BX20261116014", "配件到了").code,
    again: snap.claimException(users.worker1, "BX20261116014", "再认领一次").code,
  },
};

process.stdout.write(JSON.stringify(report));
