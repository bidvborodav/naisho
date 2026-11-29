import json

from naisho.render import to_json, to_srt, to_txt

CHUNKS = [
    (0.0, 2.5, "SPEAKER_01", "Добрий день"),
    (3725.5, 3730.0, "SPEAKER_00", "Дякую"),
    (3731.0, 3732.0, "SPEAKER_01", "Будь ласка"),
]


def test_txt_numbers_speakers_by_first_appearance():
    assert to_txt(CHUNKS).splitlines() == [
        "[00:00:00] Speaker 1: Добрий день",
        "[01:02:05] Speaker 2: Дякую",
        "[01:02:11] Speaker 1: Будь ласка",
    ]


def test_srt_format():
    first = to_srt(CHUNKS).split("\n\n")[0]
    assert first == "1\n00:00:00,000 --> 00:00:02,500\nSpeaker 1: Добрий день"
    assert "01:02:05,500 --> 01:02:10,000" in to_srt(CHUNKS)


def test_json_roundtrip_keeps_unicode():
    data = json.loads(to_json(CHUNKS))
    assert data[1] == {
        "start": 3725.5,
        "end": 3730.0,
        "speaker": "Speaker 2",
        "text": "Дякую",
    }
    assert "Дякую" in to_json(CHUNKS)
