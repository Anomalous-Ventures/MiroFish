from pathlib import Path
import ast
import re


WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/build-deploy.yml"


def test_gitops_promotion_is_digest_only_and_pr_gated():
    source = WORKFLOW.read_text()

    assert "cat > deployments/08-ai/llm/mirofish" not in source
    assert "git push origin HEAD:main" not in source
    assert "deployments/08-ai/llm/mirofish/deployment.yaml" in source
    assert "expected exactly one pinned MiroFish image" in source
    assert "Kustomize and static policy" in source
    assert 'gh pr merge "$pr_number"' in source
    assert "APPS_GITOPS_TOKEN" in source
    assert "permission-checks: read" in source
    assert "permission-contents: write" not in source
    assert 'GH_TOKEN="$CHECKS_TOKEN" gh api' in source
    assert "contents: read" in source


def test_critical_patch_uses_native_image_and_trusted_test_runner():
    source = WORKFLOW.read_text()
    build = source.split('  build-and-push:\n', 1)[1].split('  test:\n', 1)[0]
    assert re.findall(r'^    runs-on: (.+)$', build, re.M) == ['stax-builder']
    routes = re.findall(r'runs-on: \$\{\{ (.*?) \}\}', source)
    assert len(routes) == 1
    expression = routes[0].replace('&&', 'and').replace('||', 'or')
    for original, name in [
        ('github.event.pull_request.head.repo.full_name', 'head_repo'),
        ('github.event.pull_request.number', 'number'),
        ('github.repository', 'repo'), ('github.event_name', 'event'),
        ('github.base_ref', 'base'), ('github.head_ref', 'branch'),
    ]:
        expression = expression.replace(original, name)
    tree = ast.parse(expression, mode='eval')
    allowed = (ast.Expression, ast.BoolOp, ast.Compare, ast.Name, ast.Load,
               ast.Constant, ast.And, ast.Or, ast.Eq)
    assert all(isinstance(node, allowed) for node in ast.walk(tree))
    good = dict(head_repo='Anomalous-Ventures/MiroFish', repo='Anomalous-Ventures/MiroFish',
                number=97, event='pull_request', base='main',
                branch='dependabot/uv/backend/anyio-4.14.2')
    cases = [({}, 'stax-arm64'),
             ({'number': 103, 'branch': 'codex/mirofish-native-image-ci-20261130'}, 'stax-arm64')]
    cases += [(change, 'stax-builder') for change in [
        {'head_repo': 'untrusted/fork'}, {'repo': 'other/repository'},
        {'number': 98}, {'event': 'push'}, {'base': 'other'}, {'branch': 'other'},
        {'number': 103, 'branch': 'codex/mirofish-native-image-ci-20261130-other'},
        {'number': 102, 'branch': 'codex/mirofish-critical-ci-20261130'},
    ]]
    for change, expected in cases:
        assert eval(compile(tree, '<runner-route>', 'eval'), {'__builtins__': {}},
                    {**good, **change}) == expected
    assert 'platforms: linux/amd64' in source
