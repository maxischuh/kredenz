import pytest
from app.core.local_time import local_time_options


def test_spring_gap_is_not_silently_moved_and_fall_fold_requires_a_choice():
    assert local_time_options('2027-03-28T02:30', 'Europe/Berlin') == []
    assert local_time_options('2027-10-31T02:30', 'Europe/Berlin') == [
        '2027-10-31T02:30:00+02:00', '2027-10-31T02:30:00+01:00']
    assert local_time_options('2027-01-04T20:30', 'Europe/Berlin') == ['2027-01-04T20:30:00+01:00']


def test_half_hour_fold_and_non_european_offsets_use_household_timezone():
    assert local_time_options('2027-04-04T01:45', 'Australia/Lord_Howe') == [
        '2027-04-04T01:45:00+11:00', '2027-04-04T01:45:00+10:30']
    assert local_time_options('2027-01-04T20:30', 'Asia/Kathmandu') == ['2027-01-04T20:30:00+05:45']


def test_explicit_seconds_and_microseconds_are_not_rounded():
    assert local_time_options('2027-01-04T20:30:45.123456', 'Europe/Berlin') == ['2027-01-04T20:30:45.123456+01:00']


@pytest.mark.parametrize('value', ['2027-02-29T12:00', '2027-01-04T25:00', '2027-1-4T12:00', '2027-01-04T12:00Z'])
def test_invalid_local_values_are_rejected(value):
    with pytest.raises(ValueError):
        local_time_options(value, 'Europe/Berlin')
