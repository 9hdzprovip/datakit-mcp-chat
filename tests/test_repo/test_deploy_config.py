"""The deployment settings of the datakit MCP servers agree between files (needs neither Docker nor a database).

Adding a dataset to LibreChat means editing several files by hand (step 7 of the dataset-onboard skill); if one is
forgotten, LibreChat does not see the tools or mcp_smoke cannot call them. Every datakit service in compose.yaml (with a
DATASET variable) must appear in librechat.yaml, in depends_on of librechat, in mcp_smoke.py and in the service table of
the local-deploy skill.
"""

import ast
import unittest

import yaml

from common.settings import ROOT



def load_yaml(rel):
    return yaml.safe_load((ROOT / rel).read_text(encoding="utf-8"))


def smoke_servers():
    """Read SERVERS from scripts/ops/mcp_smoke.py with ast (no import, so the MCP library is not needed)."""
    tree = ast.parse((ROOT / "scripts" / "ops" / "mcp_smoke.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "SERVERS" for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError("không thấy SERVERS trong scripts/ops/mcp_smoke.py")


def datakit_services(compose):
    """{service name: (dataset, host port, service)} for the datakit services (with a DATASET variable)."""
    out = {}
    for name, svc in compose["services"].items():
        dataset = (svc.get("environment") or {}).get("DATASET")
        if dataset:
            host_port = svc["ports"][0].split(":")[1]
            out[name] = (dataset, host_port, svc)
    return out


class DeployConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compose = load_yaml("compose.yaml")
        cls.librechat = load_yaml("librechat/librechat.yaml")
        cls.services = datakit_services(cls.compose)
        cls.smoke = smoke_servers()

    def test_has_datakit_services(self):
        self.assertGreaterEqual(len(self.services), 1)

    def test_dataset_folder_exists(self):
        for name, (dataset, _, _) in self.services.items():
            self.assertTrue((ROOT / "datasets" / dataset / "model.yaml").exists(),
                            f"{name}: không có datasets/{dataset}/model.yaml")

    def test_allowed_host_is_service_name(self):
        for name, (_, _, svc) in self.services.items():
            self.assertEqual(svc["environment"].get("MCP_ALLOWED_HOSTS"), name, f"{name}: MCP_ALLOWED_HOSTS")

    def test_host_ports_unique(self):
        ports = [p.split(":")[1] for svc in self.compose["services"].values() for p in svc.get("ports", [])]
        self.assertEqual(len(ports), len(set(ports)), f"trùng cổng máy: {sorted(ports)}")

    def test_librechat_depends_on(self):
        depends = self.compose["services"]["librechat"]["depends_on"]
        for name in self.services:
            self.assertIn(name, depends, f"thêm {name} vào depends_on của librechat (compose.yaml)")

    def test_librechat_allowed_domains(self):
        allowed = self.librechat["mcpSettings"]["allowedDomains"]
        for name in self.services:
            self.assertIn(name, allowed, f"thêm '{name}' vào mcpSettings.allowedDomains (librechat.yaml)")

    def test_librechat_mcp_server(self):
        servers = self.librechat["mcpServers"]
        for name, (dataset, _, _) in self.services.items():
            self.assertIn(dataset, servers, f"thêm mcpServers.{dataset} (librechat.yaml)")
            self.assertEqual(servers[dataset]["url"], f"http://{name}:8000/mcp", f"mcpServers.{dataset}.url")

    def test_mcp_smoke_server(self):
        for name, (dataset, port, _) in self.services.items():
            self.assertEqual(self.smoke.get(dataset), f"http://127.0.0.1:{port}/mcp",
                             f"SERVERS['{dataset}'] trong scripts/ops/mcp_smoke.py")

    def test_local_deploy_table(self):
        text = (ROOT / ".claude" / "skills" / "local-deploy" / "SKILL.md").read_text(encoding="utf-8")
        for name, (_, port, _) in self.services.items():
            self.assertIn(f"| `{name}` | {port} |", text, f"thêm {name} vào bảng service của skill local-deploy")


if __name__ == "__main__":
    unittest.main()
