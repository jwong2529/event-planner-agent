import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from backend import db
from backend.models import UserProfile
from backend.services import memory_service


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_planner.db"
    monkeypatch.setattr(db, "DATABASE_URL", f"sqlite:///{db_file}")
    db.init_db()
    return db_file


def test_upsert_and_get_participant_profiles(temp_db):
    alice = UserProfile(
        user_id="u1",
        email="alice@example.com",
        display_name="Alice",
        dietary_restrictions=["vegetarian"],
        budget_preference="$$",
        preferred_neighborhoods=["Williamsburg"],
        liked_activities=["coffee shops", "museums"],
        disliked_activities=["loud clubs"],
    )
    bob = UserProfile(
        user_id="u2",
        email="bob@example.com",
        display_name="Bob",
        liked_activities=["parks"],
    )

    memory_service.upsert_user_preferences(alice)
    memory_service.upsert_user_preferences(bob)

    all_profiles = memory_service.list_all_profiles()
    assert len(all_profiles) == 2

    by_mixed_ids = memory_service.get_participant_profiles(["u1", "bob@example.com"])
    assert {p.display_name for p in by_mixed_ids} == {"Alice", "Bob"}
    alice_loaded = next(p for p in by_mixed_ids if p.user_id == "u1")
    assert alice_loaded.dietary_restrictions == ["vegetarian"]
    assert alice_loaded.budget_preference == "$$"


def test_record_and_get_recent_plan_history(temp_db):
    memory_service.record_plan_history(
        participant_ids=["alice@example.com", "bob@example.com"],
        venue_name="Devocion",
        category="coffee shop",
        status="declined",
        feedback="Too crowded on weekends",
    )
    memory_service.record_plan_history(
        participant_ids=["carol@example.com", "dave@example.com"],
        venue_name="Central Park",
        category="park",
        status="accepted",
    )

    alice_history = memory_service.get_recent_plan_history(["alice@example.com"], limit=10)
    assert len(alice_history) == 1
    assert alice_history[0].venue_name == "Devocion"
    assert alice_history[0].status == "declined"
    assert alice_history[0].feedback == "Too crowded on weekends"


def test_extract_and_merge_preferences_with_mock_gemini(temp_db):
    alice = UserProfile(
        user_id="u1",
        email="alice@example.com",
        display_name="Alice",
        liked_activities=["Coffee Shops"],
    )
    memory_service.upsert_user_preferences(alice)

    fake_json = json.dumps(
        {
            "liked_activities": ["coffee shops", "art museums", "botanical gardens"],
            "disliked_activities": ["karaoke bars"],
            "preferred_neighborhoods": ["SoHo"],
            "dietary_restrictions": ["oat milk"],
            "budget_preference": "$$",
        }
    )
    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **_kwargs: SimpleNamespace(text=fake_json)
        )
    )

    extracted = memory_service.extract_preferences_from_events(
        [
            "Coffee at Blue Bottle in SoHo",
            "MoMA exhibit visit",
            "Brooklyn Botanic Garden walk",
        ],
        client=fake_client,
    )
    assert "art museums" in extracted["liked_activities"]
    assert extracted["budget_preference"] == "$$"

    merged = memory_service.merge_extracted_preferences("u1", extracted)
    assert merged is not None
    assert merged.liked_activities == ["Coffee Shops", "art museums", "botanical gardens"]
    assert merged.preferred_neighborhoods == ["SoHo"]
    assert merged.budget_preference == "$$"


def test_extract_preferences_handles_empty_or_missing_key():
    assert memory_service.extract_preferences_from_events([])["liked_activities"] == []
    assert (
        memory_service.extract_preferences_from_events(["Coffee at Cafe"], api_key="")["liked_activities"]
        == []
    )


def test_preference_extraction_only_sends_fixed_activity_labels():
    generate_content = Mock(return_value=SimpleNamespace(text="{}"))
    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))

    memory_service.extract_preferences_from_events(
        [
            "Coffee with Alice alice@example.com https://example.com/private\nPrivate note about Bob",
            "Meeting with Charlie",
            "https://example.com/museum",
            {
                "summary": "Exhibit with Dana",
                "description": "Private notes about karaoke",
                "location": "https://example.com/parks",
                "htmlLink": "https://example.com/calendar",
                "hangoutLink": "https://example.com/meeting",
                "attendees": [{"displayName": "Charlie", "email": "charlie@example.com"}],
                "organizer": {"displayName": "Evan"},
                "extendedProperties": {"private": {"notes": "Do not share"}},
            },
            {"summary": "Dinner with Alex", "visibility": "private"},
            {"summary": "Theater", "visibility": "confidential"},
            {"summary": "Concert", "status": "cancelled"},
        ],
        client=client,
    )

    prompt = generate_content.call_args.kwargs["contents"]
    assert prompt.split("\n\nEvents:\n")[1] == "- coffee\n- museums and exhibitions"

    generate_content.reset_mock()
    memory_service.extract_preferences_from_events(["Private appointment with Alice"], client=client)
    generate_content.assert_not_called()
