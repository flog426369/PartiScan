from partiscan import dictionaries as D


def test_one_letter_misread_by_ocr():
    # "Grosse calsse" (i read l) on page 1 of La Périchole: unnamed staff, later renamed Triangle
    assert D.match_instrument("Grosse calsse")[0]["name"] == "Bass Drum"
    assert D.match_instrument("Flâte 1")[0]["name"] == "Flute"
    # character names of an opera stay unknown
    assert D.match_instrument("Guadalena 1e cousine")[0] is None
    assert D.match_instrument("Caisse")[0] is None


def test_empty_measure_of_absent_staff_is_not_an_error():
    from partiscan.model import Event, Measure, Part, Score
    from partiscan.timing import bad_timing
    m0 = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    m0.time = (4, 4)
    sc = Score(parts=[Part(id="P1", name="Triangle", measures=[m0, Measure()])])
    assert bad_timing(sc) == []
