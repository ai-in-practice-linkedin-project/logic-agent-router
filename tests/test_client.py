from pathlib import Path

from logic_agent_router.client import OfflineMockClient
from logic_agent_router.schemas import AnalysisRequest


def test_offline_mock_client_returns_validated_response() -> None:
    fixture = Path(__file__).parent / "fixtures" / "sample_response.json"
    client = OfflineMockClient(fixture_path=fixture)

    request = AnalysisRequest(task_id="job-42", input_text="Evaluate architecture compliance.")
    result = client.analyze(request)

    assert result.task_id == "job-42"
    assert result.decision == "approved"
    assert 0.0 <= result.confidence <= 1.0
