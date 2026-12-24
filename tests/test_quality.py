from qgen.models import Question
from qgen.quality import check_bank, check_question, summarise

NOTES = ("Commercial leaders were surveyed in 2023. 90 percent expect to use gen AI solutions often over the "
         "next two years. Gen AI improves lead identification and lead nurturing for sales teams.")


def q(**kw):
    base = dict(id="x-001", type="mcq", question="Which task does gen AI improve for sales teams?",
                options=["Lead identification", "Payroll", "Office cleaning", "Building repair"],
                answer="Lead identification", topic="Sales", difficulty="easy", explanation="")
    base.update(kw)
    return Question(**base)


def checks(question, source=None):
    return {i["check"] for i in check_question(question, source)}


def test_good_question_passes():
    assert checks(q(), NOTES) == set()


def test_true_false_written_as_a_question_is_an_error():
    item = q(type="true_false", question="Is it true that gen AI improves lead nurturing?", options=["True", "False"],
             answer="True")
    assert "tf_not_statement" in checks(item)


def test_reference_to_notes_and_superlative():
    item = q(question="What is the primary goal of AI discussed in the article?")
    assert {"refers_to_source", "ambiguous_superlative"} <= checks(item)


def test_number_mismatch_with_explanation_and_notes():
    item = q(question="What share of leaders expect to use gen AI often?", options=["40%", "60%", "75%", "20%"],
             answer="40%", explanation="90 percent of leaders expect to use it often.")
    found = checks(item, NOTES)
    assert {"explanation_mismatch", "number_not_in_notes"} <= found


def test_answer_not_in_notes():
    item = q(type="short_answer", options=[], question="What risk does gen AI bring to sales?",
             answer="Quantum encryption breaks blockchain ledgers.")
    assert "not_in_notes" in checks(item, NOTES)


def test_false_statements_are_not_grounding_checked():
    item = q(type="true_false", question="Gen AI replaces all quantum computers.", options=["True", "False"],
             answer="False")
    assert checks(item, NOTES) == set()


def test_all_of_the_above_and_circular_answer():
    item = q(options=["Lead identification", "Payroll", "Cleaning", "All of the above"])
    assert "all_none_of_above" in checks(item)
    circular = q(type="short_answer", options=[], question="What do supply chain attacks exploit in supply chains?",
                 answer="Supply chain attacks.")
    assert "circular" in checks(circular)


def test_difficulty_label_checks():
    assert "difficulty_overstated" in checks(q(difficulty="hard"))
    understated = q(type="short_answer", options=[], answer="Because it scores leads faster.",
                    question="Why does gen AI improve lead identification compared with manual review?")
    assert "difficulty_understated" in checks(understated)


def test_scores_and_statuses():
    assert summarise([])["status"] == "accepted"
    warning = {"check": "w", "severity": "warning", "message": ""}
    error = {"check": "e", "severity": "error", "message": ""}
    assert summarise([warning]) == {"score": 85, "status": "accepted", "issues": [warning]}
    assert summarise([warning, warning])["status"] == "needs_review"
    assert summarise([error])["status"] == "rejected"


def test_check_bank_flags_near_duplicates_and_summarises():
    first = q()
    second = q(id="x-002", question="Which task does gen AI improve for the sales teams?")
    summary = check_bank([first, second], {"": NOTES})
    assert "near_duplicate" in {i["check"] for i in second.quality["issues"]}
    assert summary["checked"] == 2


class Reviewer:
    name, model = "fake", "fake"

    def __init__(self, reply):
        self.reply = reply

    def complete(self, system, user, *, context=None):
        return self.reply


def test_model_review_adds_issues():
    item = q()
    check_bank([item], {item.source_section: NOTES},
               review_provider=Reviewer('{"supported": false, "correct": false, "single_answer": true, '
                                        '"clear": true, "difficulty": "medium", "issues": ["wrong"]}'))
    found = {i["check"] for i in item.quality["issues"]}
    assert {"model_says_incorrect", "model_difficulty"} <= found
    assert item.quality["status"] == "rejected"
    broken = q()
    check_bank([broken], {broken.source_section: NOTES}, review_provider=Reviewer("not json"))
    assert "model_review_failed" in {i["check"] for i in broken.quality["issues"]}
