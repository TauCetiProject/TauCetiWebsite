import importlib.util
import itertools
import json
import os
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pr_tracker", ROOT / "scripts/pr_tracker.py")
tracker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tracker)

CFG = json.loads((ROOT / "tracker/config.json").read_text())
HEAD = "b" * 40


def pr(**over):
    """An open, mergeable pull request by alice, pushed on the 2nd with one green check."""
    base = {
        "number": 7, "title": "A change", "url": "https://example.org/pull/7", "state": "OPEN", "isDraft": False,
        "createdAt": "2026-12-01T00:00:00Z", "updatedAt": "2026-12-02T00:00:00Z", "closedAt": None, "mergedAt": None,
        "mergeable": "MERGEABLE", "reviewDecision": None, "body": "", "headRefOid": HEAD, "author": {"login": "alice"},
        "labels": {"nodes": []}, "comments": {"nodes": []}, "reviews": {"nodes": []}, "reviewThreads": {"nodes": []},
        "commits": {"nodes": [{"commit": {"committedDate": "2026-12-02T00:00:00Z", "statusCheckRollup": {"contexts": {"nodes": [
            {"__typename": "CheckRun", "name": "test", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": "2026-12-02T00:01:00Z"}]}}}}]},
    }
    base.update(over)
    return base


def among(stacking, shown):
    """What the page shows of each row's stacks (static/js/infra.js, `compose`): the snapshot's `stacking`
    cut to the rows shown, and `dependents` the reverse of what that leaves."""
    on = {i: [d for d in (stacking.get(i) or {}).get("stacked_on", []) if d in shown] for i in shown}
    return {i: (on[i], [d for d in (stacking.get(i) or {}).get("behind", []) if d in shown], sorted(j for j in shown if i in on[j])) for i in shown}


def comment(who, at, body="Could this be narrower?"):
    return {"author": {"login": who}, "createdAt": at, "body": body, "url": "u"}


def review(who, at, state, oid=HEAD, body=""):
    return {"author": {"login": who}, "submittedAt": at, "state": state, "body": body, "url": "u", "commit": {"oid": oid}}


def checks(*runs):
    return {"nodes": [{"commit": {"committedDate": "2026-12-02T00:00:00Z", "statusCheckRollup": {"contexts": {"nodes": [
        {"__typename": "CheckRun", "name": n, "conclusion": c, "status": "COMPLETED", "startedAt": "2026-12-02T00:01:00Z"} for n, c in runs]}}}}]}


class WhoseTurn(unittest.TestCase):
    def turn(self, **over):
        return tracker.whose_turn(pr(**over), CFG)

    def test_an_untouched_pull_request_waits_for_a_review(self):
        t = self.turn()
        self.assertEqual((t["who"], t["reason"]), ("review", "no review yet"))

    def test_a_draft_is_its_authors(self):
        self.assertEqual(self.turn(isDraft=True)["reason"], "draft")

    def test_a_draft_whose_author_answered_waits_on_whoever_asked(self):
        asked = comment("kim", "2026-12-03T00:00:00Z", "We'd like this narrower; I can push my branch here if it suits you.")
        t = self.turn(isDraft=True, comments={"nodes": [asked, comment("alice", "2026-12-03T05:00:00Z", "Yes, please push it onto this PR.")]})
        self.assertEqual((t["who"], t["on"], t["reason"]), ("reviewer", ["kim"], "answered comment (draft)"))
        # before the answer it is the author's, because of the question and not of the draft
        t = self.turn(isDraft=True, comments={"nodes": [asked]})
        self.assertEqual((t["who"], t["reason"]), ("author", "comment by kim"))
        # a push with no written reply does not hand a draft over
        t = self.turn(isDraft=True, comments={"nodes": [comment("kim", "2026-12-01T12:00:00Z")]})
        self.assertEqual((t["who"], t["reason"]), ("author", "draft"))

    def test_an_answered_draft_with_a_failing_check_or_a_conflict_stays_with_its_author(self):
        talk = {"nodes": [comment("kim", "2026-12-03T00:00:00Z"), comment("alice", "2026-12-03T05:00:00Z", "Done, please take another look.")]}
        for draft in (True, False):
            s = tracker.summarize("TauCetiWorker", pr(isDraft=draft, comments=talk, commits=checks(("test", "FAILURE"))), CFG)
            self.assertEqual((s["turn"]["who"], tracker.action(s)["do"]), ("author", "fix_checks"), draft)
            s = tracker.summarize("TauCetiWorker", pr(isDraft=draft, comments=talk, mergeable="CONFLICTING"), CFG)
            self.assertEqual((s["turn"]["who"], tracker.action(s)["do"]), ("author", "fix_conflict"), draft)

    def test_someone_asked_a_question_is_not_told_to_re_approve(self):
        # Bob approved an earlier commit; Kim then asked something on the draft and the author answered Kim.
        s = tracker.summarize("TauCetiWorker", pr(isDraft=True, reviews={"nodes": [review("bob", "2026-12-01T00:00:00Z", "APPROVED", "a" * 40)]},
                                                  comments={"nodes": [comment("kim", "2026-12-03T00:00:00Z"), comment("alice", "2026-12-03T05:00:00Z", "Yes, go ahead.")]}), CFG)
        s["group"] = None
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["on"], s["turn"]["stale_approval"], s["action"]["do"]), (["kim"], ["bob"], "re_review"))
        # while a reviewer whose own approval is stale is asked to approve again
        s = tracker.summarize("TauCetiWorker", pr(reviews={"nodes": [review("bob", "2026-12-01T00:00:00Z", "APPROVED", "a" * 40)]}), CFG)
        self.assertEqual((s["turn"]["on"], tracker.action(s)["do"], tracker.action(s, "bob")["do"]), (["bob"], "re_approve", "re_approve"))

    def test_a_comment_after_the_last_push_is_the_authors_to_answer(self):
        t = self.turn(comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z")]})
        self.assertEqual((t["who"], t["on"], t["reason"]), ("author", ["alice"], "comment by bob"))

    def test_a_reply_hands_it_back_to_the_one_who_asked(self):
        t = self.turn(comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z"), comment("alice", "2026-12-03T01:00:00Z", "Done in abc.")]})
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["bob"]))
        self.assertNotIn("code_only", t)

    def test_a_push_with_no_written_reply_is_marked(self):
        t = self.turn(comments={"nodes": [comment("bob", "2026-12-01T12:00:00Z")]})
        self.assertEqual((t["who"], t["on"], t.get("code_only")), ("reviewer", ["bob"], True))

    def test_changes_requested_then_a_push_waits_on_that_reviewer(self):
        t = self.turn(reviewDecision="CHANGES_REQUESTED", reviews={"nodes": [review("bob", "2026-12-01T12:00:00Z", "CHANGES_REQUESTED", "a" * 40, "Three findings.")]})
        self.assertEqual((t["who"], t["on"], t["reason"]), ("reviewer", ["bob"], "re-review after changes requested"))

    def test_an_approval_before_the_last_push_is_stale(self):
        t = self.turn(reviews={"nodes": [review("bob", "2026-12-01T12:00:00Z", "APPROVED", "a" * 40)]})
        self.assertEqual((t["who"], t["stale_approval"]), ("reviewer", ["bob"]))

    def test_an_approval_settles_what_the_same_reviewer_said_before_it(self):
        t = self.turn(
            reviews={"nodes": [review("bob", "2026-12-01T12:00:00Z", "CHANGES_REQUESTED", "a" * 40, "One finding."), review("bob", "2026-12-03T00:00:00Z", "APPROVED")]},
            reviewThreads={"nodes": [{"isResolved": False, "isOutdated": False, "comments": {"nodes": [comment("bob", "2026-12-02T23:59:40Z", "A nit, not blocking.")]}}]})
        self.assertEqual((t["who"], t["reason"], t["approved_by"]), ("review", "approved, not merged", ["bob"]))

    def test_a_conflict_or_a_failing_check_is_the_authors(self):
        self.assertEqual(self.turn(mergeable="CONFLICTING")["reason"], "merge conflict")
        self.assertEqual(self.turn(commits=checks(("lint", "FAILURE"), ("test", "SUCCESS")))["reason"], "failing check: lint")

    def test_a_check_listed_as_flaky_does_not_fail_the_pull_request(self):
        cfg = dict(CFG, flaky_checks=["lint"])
        p = pr(commits=checks(("lint", "FAILURE")))
        self.assertEqual(tracker.checks(p, cfg), {"state": "green", "failing": [], "incomplete": [], "flaky": ["lint"], "approval": [],
                                                  "pending": [], "optional": [], "unapproved": []})
        self.assertEqual(tracker.whose_turn(p, cfg)["who"], "review")

    def test_bots_and_automated_notices_are_not_reviewers(self):
        t = self.turn(comments={"nodes": [comment("tauceti-review-bot", "2026-12-03T00:00:00Z"), comment("carol", "2026-12-03T00:00:00Z", "<!--tauceti-scoreboard--> ## AI review")]})
        self.assertEqual(t["who"], "review")

    def test_a_second_account_of_the_author_replies_for_the_author(self):
        t = tracker.whose_turn(pr(author={"login": "roed-math"}, comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z"), comment("roed314", "2026-12-03T01:00:00Z", "Agreed, done.")]}), CFG)
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["bob"]))

    CLEAN = [
        "Follow-up review of `ad68`. **Both previous findings are resolved. I found no additional actionable issues in this revision.**",
        "Reviewed commit `b1d3`. **No changes requested; I found no actionable issues in this PR.** I checked the path.",
        "🤖 AI-assisted review using ChatGPT, at `8cba`. No actionable issues found; no changes requested.",
        "Reviewed `c80f` against `469c`. **No blocking correctness findings.** I checked the lock exchange.",
        "Re-reviewed `86fa`. **All three P2 findings from the last round are fixed. I found no new actionable issues and have no further requested changes.**",
        "🤖 AI review (claude) of 5efe. Verdict: APPROVE. Reviewed head: 5efe.",
        # follow-ups whose prose uses words that also ask for things
        "Re-reviewed `d924`. **All findings from the previous rounds are addressed. I found no additional actionable issues.** "
        "I reran the configuration path for an active legacy host with an outstanding slot.",
        "**The malformed-prerequisite finding is resolved.** `candidates` now follows the unresolved dependency closure of pending items.",
        "Follow-up at `f46f`. Both original findings are resolved: scoped colon-qualified section IDs retain the intended target.",
        "The reported unknown/noninteger fingerprint-rule regression is fixed at `6bfeb4e`. I reran the original reproduction.",
        "The example raised in my earlier review is corrected. No outstanding finding in this PR's own increment.",
        "**All three findings from the earlier rounds are addressed. I found no additional actionable issues in this pass.** "
        "The auto-merge `enable` job still fails because the GitHub App lacks `workflows` permission.",
        "GRH now has 3,200 items and 467 unresolved reference occurrences. No new independent finding in the merge.",
        "The inherited failure is fixed. No independent new shared-state/key defect was found.",
    ]
    ASKING = [
        "Reviewed `9ed9`. I found one issue to address.\n\n### [P2] Mint the signers token after the walk",
        "🤖 AI-assisted review. Two changes requested:\n\n### 1. [P1] Make the fallback explicit",
        "Re-reviewed `3c85`. **Seven of the eight previous findings are addressed.** I also found five further issues.",
        "Reviewed head `1fa1`.\n\n### P2 — Make the new comment link forge-aware before merging",
        "## Review: CHANGES NEEDED\nThe core filter looks sound. Three issues remain.",
        "Reviewed `abc`. No blocking findings in the Fleet half, but I found one issue in the Worker half.",
        "Could this be split so the production parts land first?",
        "Re-reviewed the latest commit. No new issues found. The previous issue is still unresolved; please fix it before merging.",
        "No blocking issues; a few changes requested inline.",
        "No new findings. The lock-order problem is not yet addressed.",
        "Not all previous findings are resolved.",
        "Not all the findings from the last round have been addressed. No new issues.",
        "Not every reported regression is fixed; I found no other actionable issues.",
        "No new issues. The finding about the lock order still stands.",
        "Both previous findings are resolved. One issue remains open: the retry loses the request.",
        "Seven of the eight previous findings are addressed; the eighth is not yet fixed.",
        "<!--tauceti-rubric:documentation--> ### 🟡 documentation — request_changes\nNo other issues.",
    ]

    def test_which_reviews_say_they_found_nothing(self):
        for body in self.CLEAN:
            self.assertTrue(tracker.no_findings(body, CFG), body)
        for body in self.ASKING:
            self.assertFalse(tracker.no_findings(body, CFG), body)

    def test_a_clean_ai_review_from_the_authors_account_asks_nothing_and_is_not_a_review(self):
        t = self.turn(comments={"nodes": [comment("alice", "2026-12-03T00:00:00Z", self.CLEAN[0])]})
        self.assertEqual((t["who"], t["reason"]), ("review", "no review yet"), "it still needs someone else's review")
        self.assertEqual([(c["by"], c.get("ai")) for c in t["no_findings"]], [("alice", True)])
        p = tracker.summarize("TauCetiWorker", pr(comments={"nodes": [comment("alice", "2026-12-03T00:00:00Z", self.CLEAN[0])]}), CFG)
        self.assertEqual(tracker.action(p)["do"], "first_review")

    def test_someone_elses_clean_review_is_not_a_question_and_not_an_approval(self):
        t = self.turn(comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z", self.CLEAN[1])]})
        self.assertEqual((t["who"], t["on"], t["reason"], t["approved_by"]), ("review", [], "reviewed without findings by bob, not approved", []))
        # one made before the last push says nothing about the head: like a stale approval, bob looks again
        t = self.turn(comments={"nodes": [comment("bob", "2026-12-01T00:00:00Z", self.CLEAN[1])]})
        self.assertEqual((t["who"], t["on"], t["reason"], t["no_findings"]), ("reviewer", ["bob"], "reviewed an earlier commit without findings", []))
        # and an earlier unanswered question is not settled by a later clean review from someone else
        t = self.turn(comments={"nodes": [comment("carol", "2026-12-03T00:00:00Z"), comment("bob", "2026-12-03T01:00:00Z", self.CLEAN[1])]})
        self.assertEqual((t["who"], t["reason"]), ("author", "comment by carol"))

    def test_a_clean_review_settles_what_the_same_reviewer_asked_before(self):
        # an AI review from the author's account finds something, the author fixes and replies, the AI review comes back clean
        history = [comment("alice", "2026-12-03T00:00:00Z", self.ASKING[0]), comment("alice", "2026-12-03T01:00:00Z", "Addressed in abc."),
                   comment("alice", "2026-12-03T02:00:00Z", self.CLEAN[0])]
        t = self.turn(comments={"nodes": history})
        self.assertEqual((t["who"], t["on"], t["reason"]), ("review", [], "no review yet"), "not waiting on the author's own AI review")
        # the same from another reviewer: their clean second look ends their request, and nobody else's
        history = [comment("carol", "2026-12-02T12:00:00Z"), comment("bob", "2026-12-03T00:00:00Z", self.ASKING[0]),
                   comment("alice", "2026-12-03T01:00:00Z", "Addressed in abc."), comment("bob", "2026-12-03T02:00:00Z", self.CLEAN[1])]
        t = self.turn(comments={"nodes": history})
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["carol"]))

    def test_no_new_issues_does_not_drop_a_request_that_still_stands(self):
        # Bob asks, Carol approves the head, Bob comes back: nothing new, but his issue is still open.
        history = dict(comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z", "Please fix the lock order."),
                                           comment("bob", "2026-12-03T02:00:00Z", self.ASKING[-3])]},
                       reviews={"nodes": [review("carol", "2026-12-03T01:00:00Z", "APPROVED")]})
        s = tracker.summarize("TauCetiWorker", pr(**history), CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["who"], s["ready"], s["action"]["do"]), ("author", False, "answer"))

    def test_a_clean_summary_does_not_settle_an_open_review_thread(self):
        # a plain review whose summary reads clean, submitted with an inline request that is still open
        thread = {"isResolved": False, "isOutdated": False, "opening": {"nodes": [dict(comment("bob", "2026-12-03T00:00:00Z", "Rename this."), url="t1")]},
                  "comments": {"nodes": [dict(comment("bob", "2026-12-03T00:00:00Z", "Rename this."), url="t1")]}}
        for summary in ("No blocking issues; a few changes requested inline.", "No blocking findings."):
            s = tracker.summarize("TauCetiWorker", pr(reviews={"nodes": [review("bob", "2026-12-03T00:00:05Z", "COMMENTED", body=summary)]},
                                                      reviewThreads={"nodes": [thread]}), CFG)
            s["action"] = tracker.action(s)
            self.assertEqual((s["turn"]["who"], s["ready"], s["action"]["do"]), ("author", False, "answer"), summary)
        self.assertEqual(s["turn"]["reason"], "review thread by bob", "with a clean summary it is the thread that still asks")

    def test_a_clean_review_settles_only_when_it_is_of_the_head(self):
        """Bob finds something, then reports nothing to change; Carol approves the head. Whether Bob's
        clean review settles his finding depends on whether it is about the head, not on its date."""
        A, B = "a" * 40, HEAD   # the head is B, pushed on the 2nd
        FINDING, CLEAN = "[P2] The new retry branch loses the request. Please preserve it.", "All previous findings have been fixed. No actionable issues found."
        carol = review("carol", "2026-12-03T03:00:00Z", "APPROVED", B)

        def outcome(finding, clean, comments=()):
            s = tracker.summarize("TauCetiWorker", pr(reviewDecision="APPROVED", reviews={"nodes": [r for r in (finding, clean, carol) if r]},
                                                      comments={"nodes": list(comments)}), CFG)
            s["group"] = None
            s["action"] = tracker.action(s)
            return s["turn"]["who"], s["ready"], s["action"]["do"], [c["by"] for c in s["turn"]["no_findings"]], "bob" in tracker.queues([s])

        kept, settled = ("author", False, "answer", [], False), ("review", True, "merge", ["bob"], False)
        # a finding on the head, then a late clean review of the older commit
        self.assertEqual(outcome(review("bob", "2026-12-03T01:00:00Z", "COMMENTED", B, FINDING), review("bob", "2026-12-03T02:00:00Z", "COMMENTED", A, CLEAN)), kept)
        # the finding is a comment made after the head arrived; the late clean review still names the older commit
        self.assertEqual(outcome(None, review("bob", "2026-12-03T02:00:00Z", "COMMENTED", A, CLEAN), [comment("bob", "2026-12-03T01:00:00Z", FINDING)]), kept)
        # the ordinary cycle: a finding on the previous commit, the fix pushed, a clean review of the head
        self.assertEqual(outcome(review("bob", "2026-12-01T01:00:00Z", "COMMENTED", A, FINDING), review("bob", "2026-12-03T02:00:00Z", "COMMENTED", B, CLEAN)), settled)
        self.assertEqual(outcome(review("bob", "2026-12-01T01:00:00Z", "COMMENTED", A, FINDING), review("bob", "2026-12-03T02:00:00Z", "COMMENTED", B, CLEAN),
                                 [comment("alice", "2026-12-02T12:00:00Z", "Fixed in the new head.")]), settled)
        # both about the head
        self.assertEqual(outcome(review("bob", "2026-12-03T01:00:00Z", "COMMENTED", B, FINDING), review("bob", "2026-12-03T02:00:00Z", "COMMENTED", B, CLEAN)), settled)

    def test_a_follow_up_of_the_head_in_a_reviewers_own_words_settles_and_waits_for_an_approval(self):
        # Bob finds something at A, the author pushes the head, Bob's follow-up of the head says it is resolved.
        finding = review("bob", "2026-12-01T12:00:00Z", "COMMENTED", "a" * 40, "[P2] The retry loses the request.")
        follow = review("bob", "2026-12-03T00:00:00Z", "COMMENTED", HEAD, "Both original findings are resolved.")
        s = tracker.summarize("TauCetiWorker", pr(reviews={"nodes": [finding, follow]}), CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["who"], s["turn"]["reason"], s["action"]["do"]), ("review", "reviewed without findings by bob, not approved", "approve"))

    def test_a_settled_finding_stays_settled_when_the_author_pushes_again(self):
        # Bob's finding at A, his clean follow-up of C, then another push: A stays settled, and Bob looks at the new head
        history = {"nodes": [{"commit": {"oid": o}} for o in ("a" * 40, "c" * 40, HEAD)]}
        finding = review("bob", "2026-12-01T12:00:00Z", "COMMENTED", "a" * 40, "[P2] The retry loses the request.")
        follow = review("bob", "2026-12-01T18:00:00Z", "COMMENTED", "c" * 40, "Both original findings are resolved.")
        s = tracker.summarize("TauCetiWorker", pr(history=history, reviews={"nodes": [finding, follow]}), CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["who"], s["turn"]["on"], s["turn"]["reason"], s["action"]["do"]),
                         ("reviewer", ["bob"], "reviewed an earlier commit without findings", "re_review"))
        self.assertTrue(s["action"]["links"]["compare"].endswith(f"{'c' * 40}..{HEAD}"))
        # the same with both commits rewritten away by a rebase: time decides
        s = tracker.summarize("TauCetiWorker", pr(history={"nodes": [{"commit": {"oid": HEAD}}]}, reviews={"nodes": [finding, follow]}), CFG)
        self.assertEqual(s["turn"]["reason"], "reviewed an earlier commit without findings")
        # and comments made before the push, an AI review's finding and its clean follow-up, likewise
        talk = [comment("alice", "2026-12-01T06:00:00Z", "Reviewed `a`. I found one issue to address."),
                comment("alice", "2026-12-01T20:00:00Z", "Re-reviewed `c`. **Both previous findings are resolved. I found no additional actionable issues.**")]
        self.assertEqual(self.turn(comments={"nodes": talk})["reason"], "no review yet")
        # but a clean review of a commit earlier than the finding's settles nothing
        early = review("bob", "2026-12-01T18:00:00Z", "COMMENTED", "a" * 40, "No actionable issues found.")
        later = review("bob", "2026-12-01T12:00:00Z", "COMMENTED", "c" * 40, "[P2] The retry loses the request.")
        t = tracker.whose_turn(pr(history=history, reviews={"nodes": [later, early]}), CFG)
        self.assertEqual((t["who"], t["on"], t.get("code_only")), ("reviewer", ["bob"], True), "the finding stands; the author pushed since")

    def test_amending_a_cleanly_reviewed_commit_does_not_bring_its_finding_back(self):
        # An AI review from the author's account: a finding on A, then a clean review of C. The author
        # then appends a commit, amends C, or rewrites both: in each case the finding stays settled.
        A, C = "a" * 40, "c" * 40
        mark = "<!--tauceti-rubric:correctness--> "
        finding = review("alice", "2026-12-01T06:00:00Z", "COMMENTED", A, mark + "### 🟡 correctness — request_changes\nThe retry loses the request.")
        clean = review("alice", "2026-12-01T20:00:00Z", "COMMENTED", C, mark + "### ✅ correctness — approve\nBoth previous findings are resolved. No actionable issues found.")
        for name, commits in (("appended", (A, C, HEAD)), ("amended", (A, HEAD)), ("rewritten", (HEAD,))):
            p = pr(history={"nodes": [{"commit": {"oid": o}} for o in commits]}, reviews={"nodes": [finding, clean]})
            s = tracker.summarize("TauCetiWorker", p, CFG)
            self.assertEqual((s["turn"]["who"], s["turn"]["on"], tracker.action(s)["do"]), ("review", [], "first_review"), name)
        # while a clean review of a commit that is still there, and earlier than the finding's, settles nothing
        early = review("alice", "2026-12-01T20:00:00Z", "COMMENTED", A, mark + "No actionable issues found.")
        late = review("alice", "2026-12-01T06:00:00Z", "COMMENTED", C, mark + "### 🟡 correctness — request_changes\nThe retry loses the request.")
        p = pr(history={"nodes": [{"commit": {"oid": o}} for o in (A, C, HEAD)]}, reviews={"nodes": [late, early]})
        self.assertNotEqual(tracker.action(tracker.summarize("TauCetiWorker", p, CFG))["do"], "first_review")

    def test_a_clean_review_of_an_earlier_head_goes_back_to_its_reviewer(self):
        # Bob found nothing at A and has not looked since the author pushed the head: like a stale approval
        s = tracker.summarize("TauCetiWorker", pr(reviews={"nodes": [review("bob", "2026-12-01T18:00:00Z", "COMMENTED", "a" * 40, "No actionable issues found.")]}), CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["who"], s["turn"]["on"], s["turn"]["reason"], s["action"]["do"]),
                         ("reviewer", ["bob"], "reviewed an earlier commit without findings", "re_review"))
        self.assertTrue(s["action"]["links"]["compare"].endswith(f"{'a' * 40}..{HEAD}"))

    def test_someone_elses_clean_review_of_the_head_is_listed_for_an_approval(self):
        s = tracker.summarize("TauCetiWorker", pr(reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "COMMENTED", HEAD, self.CLEAN[1])]}), CFG)
        s["group"] = None
        s["action"] = tracker.action(s)
        self.assertEqual(s["action"]["do"], "approve")
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            tracker.write_queues(Path(d), {"generated_at": "2026-12-04T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [s]}, "https://example.org/")
            q = json.loads((Path(d) / "infra/unreviewed.json").read_text())
            self.assertEqual(([i["number"] for i in q["approve"]], q["first_review"]), ([7], []))

    def test_a_queued_run_does_not_make_a_review_of_the_head_look_older_than_the_push(self):
        # pushed at 19:10 (the check suite), reviewed at 19:16, and a runner took the first check at 20:02
        commits = {"nodes": [{"commit": {"committedDate": "2026-12-07T19:09:49Z", "checkSuites": {"nodes": [{"createdAt": "2026-12-07T19:10:30Z"}]},
                                         "statusCheckRollup": {"contexts": {"nodes": [
            {"__typename": "CheckRun", "name": "test", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": "2026-12-07T20:02:31Z"}]}}}}]}
        finding = review("bob", "2026-12-07T19:03:55Z", "COMMENTED", "a" * 40, "[P2] Preserve the transport-wait override.")
        fixed = review("bob", "2026-12-07T19:16:08Z", "COMMENTED", HEAD, "The reported transport-wait regression is fixed at `b9cf9da`.")
        p = pr(commits=commits, reviews={"nodes": [finding, fixed]})
        self.assertEqual(tracker.pushed_at(p), "2026-12-07T19:10:30Z")
        self.assertEqual(tracker.whose_turn(p, CFG)["reason"], "reviewed without findings by bob, not approved")
        # with no suite read, a review of the head still bounds the push from above
        del commits["nodes"][0]["commit"]["checkSuites"]
        self.assertEqual(tracker.pushed_at(p), "2026-12-07T19:16:08Z")

    def test_a_finding_on_the_head_stays_when_it_is_what_bounds_the_push_time(self):
        # The head was committed at 19:09; Bob's finding on it came at 19:16; the first check started at 20:02;
        # Carol approved at 20:04. The push is dated by Bob's review, to the second: he must not vanish.
        def history(suite=None):
            commit = {"committedDate": "2026-12-07T19:09:49Z", "statusCheckRollup": {"contexts": {"nodes": [
                {"__typename": "CheckRun", "name": "test", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": "2026-12-07T20:02:31Z"}]}}}
            if suite:
                commit["checkSuites"] = {"nodes": [{"createdAt": suite}]}
            return {"nodes": [{"commit": commit}]}
        bob = review("bob", "2026-12-07T19:16:08Z", "COMMENTED", HEAD, "[P2] The retry drops the request.")
        carol = review("carol", "2026-12-07T20:04:00Z", "APPROVED", HEAD)
        for suite in (None, "2026-12-07T20:01:00Z", "2026-12-07T19:10:30Z"):
            p = pr(reviewDecision="APPROVED", commits=history(suite), reviews={"nodes": [bob, carol]})
            s = tracker.summarize("TauCetiWorker", p, CFG)
            s["action"] = tracker.action(s)
            self.assertEqual((s["turn"]["who"], s["turn"]["reason"], s["ready"], s["action"]["do"]), ("author", "review by bob", False, "answer"), suite)
        # and once the author has replied, it is Bob's again
        p = pr(reviewDecision="APPROVED", commits=history(), reviews={"nodes": [bob, carol]}, comments={"nodes": [comment("alice", "2026-12-07T21:00:00Z", "Not a bug: see the caller.")]})
        self.assertEqual((tracker.whose_turn(p, CFG)["who"], tracker.whose_turn(p, CFG)["on"]), ("reviewer", ["bob"]))

    def test_an_inline_finding_on_the_head_stays_when_its_review_bounds_the_push_time(self):
        # As above, but Bob's finding is inline: his review has no summary, and its open thread's comment
        # has the review's timestamp to the second (TauCeti#50273 has this shape). The thread comment
        # belongs to a review of the head, so it too came after the push, whichever of the two sorts last.
        def history(suite=None):
            commit = {"committedDate": "2026-12-07T19:09:49Z", "statusCheckRollup": {"contexts": {"nodes": [
                {"__typename": "CheckRun", "name": "test", "conclusion": "SUCCESS", "status": "COMPLETED", "startedAt": "2026-12-07T20:02:31Z"}]}}}
            if suite:
                commit["checkSuites"] = {"nodes": [{"createdAt": suite}]}
            return {"nodes": [{"commit": commit}]}
        ask = "[P2] This retry loses the request."
        bob = dict(review("bob", "2026-12-07T19:16:08Z", "COMMENTED", HEAD), url="r1", comments={"nodes": [{"body": ask}]})
        inline = dict(comment("bob", "2026-12-07T19:16:08Z", ask), url="t1", pullRequestReview={"commit": {"oid": HEAD}})
        thread = {"isResolved": False, "isOutdated": False, "opening": {"nodes": [inline]}, "comments": {"nodes": [inline]}}
        carol = review("carol", "2026-12-07T20:04:00Z", "APPROVED", HEAD)
        for suite in (None, "2026-12-07T20:01:00Z", "2026-12-07T19:10:30Z"):
            p = pr(reviewDecision="APPROVED", commits=history(suite), reviews={"nodes": [bob, carol]}, reviewThreads={"nodes": [thread]})
            s = tracker.summarize("TauCetiWorker", p, CFG)
            s["action"] = tracker.action(s)
            self.assertEqual((s["turn"]["who"], s["turn"]["on"], s["ready"], s["action"]["do"]), ("author", ["alice"], False, "answer"), suite)
        # the thread outlives Bob's own clean second look at the head, which settles his review but not the thread
        again = review("bob", "2026-12-07T19:30:00Z", "COMMENTED", HEAD, "No actionable issues found.")
        p = pr(reviewDecision="APPROVED", commits=history(), reviews={"nodes": [bob, again, carol]}, reviewThreads={"nodes": [thread]})
        self.assertEqual((tracker.whose_turn(p, CFG)["who"], tracker.whose_turn(p, CFG)["reason"]), ("author", "review thread by bob"))
        # an actual reply, or a later push, hands it back to Bob
        p = pr(reviewDecision="APPROVED", commits=history(), reviews={"nodes": [bob, carol]}, reviewThreads={"nodes": [thread]},
               comments={"nodes": [comment("alice", "2026-12-07T21:00:00Z", "Not a bug: see the caller.")]})
        self.assertEqual((tracker.whose_turn(p, CFG)["who"], tracker.whose_turn(p, CFG)["on"]), ("reviewer", ["bob"]))
        later = dict(inline, pullRequestReview={"commit": {"oid": "a" * 40}})
        p = pr(reviewDecision="APPROVED", commits=history("2026-12-07T19:20:00Z"), reviews={"nodes": [dict(bob, commit={"oid": "a" * 40}), carol]},
               reviewThreads={"nodes": [dict(thread, opening={"nodes": [later]}, comments={"nodes": [later]})]})
        self.assertEqual((tracker.whose_turn(p, CFG)["who"], tracker.whose_turn(p, CFG)["on"]), ("reviewer", ["bob"]))

    def test_a_negated_resolution_is_not_a_clean_review(self):
        # Bob finds something in the head, then says not all of it is resolved; Carol approves the head.
        finding = review("bob", "2026-12-03T01:00:00Z", "COMMENTED", HEAD, "[P2] The retry drops the request.")
        carol = review("carol", "2026-12-03T03:00:00Z", "APPROVED", HEAD)

        def outcome(words):
            s = tracker.summarize("TauCetiWorker", pr(reviewDecision="APPROVED", reviews={"nodes": [
                finding, review("bob", "2026-12-03T02:00:00Z", "COMMENTED", HEAD, words), carol]}), CFG)
            s["action"] = tracker.action(s)
            return s["turn"]["who"], s["ready"], s["action"]["do"], [c["by"] for c in s["turn"]["no_findings"]]
        self.assertEqual(outcome("All previous findings are resolved."), ("review", True, "merge", ["bob"]))
        for words in ("Not all previous findings are resolved.", "Not all of the earlier findings have been addressed.",
                      "Not every finding from the last round is fixed."):
            self.assertEqual(outcome(words), ("author", False, "answer", []), words)

    def test_an_inline_acknowledgement_does_not_settle_the_reviewers_other_findings(self):
        # Bob's review of A lists two findings. The author pushes the head, fixing only the documentation, and
        # says so. Bob answers in the documentation thread, which is resolved: his reply is a review of the
        # head with no summary. Carol approves the head. The retry finding is still Bob's request.
        A = "a" * 40
        two = review("bob", "2026-12-01T12:00:00Z", "COMMENTED", A,
                     "Two findings.\n\n### [P2] The retry loses the request.\n\n### [P2] The documentation gives the wrong cutoff.")
        reply = comment("alice", "2026-12-02T12:00:00Z", "The new commit fixes the documentation. The retry fix is still in progress.")
        ack = dict(review("bob", "2026-12-03T00:00:00Z", "COMMENTED", HEAD), url="r2", comments={"nodes": [{"body": "The documentation issue is resolved."}]})
        carol = review("carol", "2026-12-03T01:00:00Z", "APPROVED", HEAD)
        resolved = {"isResolved": True, "isOutdated": False, "opening": {"nodes": [dict(comment("bob", "2026-12-01T11:59:00Z", "The cutoff is wrong."), url="t1")]},
                    "comments": {"nodes": [dict(comment("bob", "2026-12-03T00:00:00Z", "The documentation issue is resolved."), url="t2")]}}
        s = tracker.summarize("TauCetiWorker", pr(reviewDecision="APPROVED", reviews={"nodes": [two, ack, carol]}, comments={"nodes": [reply]},
                                                  reviewThreads={"nodes": [resolved]}), CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["who"], s["ready"], s["action"]["do"], s["turn"]["no_findings"]), ("author", False, "answer", []))
        # the same words as the summary of a review of the head are Bob's verdict on it, and settle his earlier review
        s = tracker.summarize("TauCetiWorker", pr(reviewDecision="APPROVED", reviews={"nodes": [two, dict(ack, body="Both findings are resolved."), carol]},
                                                  comments={"nodes": [reply]}), CFG)
        self.assertEqual((s["turn"]["who"], [c["by"] for c in s["turn"]["no_findings"]]), ("review", ["bob"]))

    def test_a_review_engine_posting_from_the_authors_account_is_not_the_authors_reply(self):
        # TauCeti#50273: sqrt-of-2's rubric findings, the author contests one inline, then the review engine
        # (run from the author's account) re-reviews and says the finding stands
        def inline(who, at, state, body):
            return {"author": {"login": who}, "submittedAt": at, "state": state, "body": "", "url": at,
                    "commit": {"oid": HEAD}, "comments": {"nodes": [{"body": body}]}}
        def thread(*cs):
            nodes = [dict(comment(w, at, b), url=at) for w, at, b in cs]
            return {"isResolved": False, "isOutdated": False, "opening": {"nodes": nodes[:1]}, "comments": {"nodes": nodes[-1:]}}
        ask = "<!--tauceti-rubric:documentation--> ### 🟡 documentation — request_changes\nThe docs contradict the cutoff."
        stands = "<!--tauceti-reply:documentation:through:1--> **Re: your reply** re-reviewed on `6ea1`; the finding stands."
        contest = "Contesting this finding: the rubric does not apply to these links."
        reviews = [inline("sqrt-of-2", "2026-12-07T19:39:18Z", "COMMENTED", ask), inline("alice", "2026-12-07T19:50:31Z", "COMMENTED", contest),
                   inline("alice", "2026-12-07T20:23:19Z", "COMMENTED", stands)]
        threads = [thread(("sqrt-of-2", "2026-12-07T19:39:19Z", ask), ("alice", "2026-12-07T20:23:19Z", stands))]
        t = self.turn(reviews={"nodes": reviews}, reviewThreads={"nodes": threads})
        self.assertEqual((t["who"], t["on"], t["event"]["by"], t["event"].get("ai")), ("author", ["alice"], "alice", True))
        # the author's own inline reply, with no marker, is still the author's reply
        t = self.turn(reviews={"nodes": reviews[:2]}, reviewThreads={"nodes": [thread(("sqrt-of-2", "2026-12-07T19:39:19Z", ask), ("alice", "2026-12-07T19:50:31Z", contest))]})
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["sqrt-of-2"]))

    def test_a_changes_requested_review_is_never_read_as_clean(self):
        t = self.turn(reviewDecision="CHANGES_REQUESTED", reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "CHANGES_REQUESTED", body="No blocking findings in the first half.")]})
        self.assertEqual((t["who"], t["reason"]), ("author", "changes requested by bob"))

    def test_which_comments_from_the_authors_account_are_ai_reviews(self):
        reviews = [":robot: AI-assisted review using ChatGPT (GPT-6 Astra Pro). Reviewed `abc`.",
                   ":robot: AI-assisted follow-up review using ChatGPT (GPT-6 Astra Pro).", ":robot: Follow-up AI-assisted review using ChatGPT.",
                   "🤖 AI-assisted follow-up review using GPT-6 Astra Pro at `abc`.", "AI-assisted follow-up review (ChatGPT) of `abc`, against base `def`.",
                   ":robot: Review at `abc`. **1. The CLI still trusts any poster.**", "## Follow-up review of `abc`", "Re-reviewed head `abc`, including the fix.",
                   "Reviewed commit `abc`.", "Third review of `abc`."]
        replies = ["Reply to the review of `abc`. Both findings are repaired in `def`.", ":robot: Since the review at `abc` (now `def`): 1. The CLI takes a board only from a signer.",
                   ":robot: Addressed at `abc`. **[P2] A late clean review of an older commit.**", "🤖 Round 3, at `abc`. Both taken.",
                   "Reply to the re-review of `abc`: the point is right.", "This is ready for review."]
        for body in reviews:
            self.assertTrue(re.search(CFG["self_review"], body, re.I), body)
        for body in replies:
            self.assertFalse(re.search(CFG["self_review"], body, re.I), body)

    def test_a_review_posted_from_the_authors_account_asks_the_author(self):
        t = self.turn(comments={"nodes": [comment("alice", "2026-12-03T00:00:00Z", "Reviewed `abc`. I found one issue to address.")]})
        self.assertEqual((t["who"], t["reason"], t["event"]["by"]), ("author", "comment by alice (AI review)", "alice"))

    def test_an_answered_ai_review_goes_back_to_the_account_that_ran_it(self):
        p = tracker.summarize("TauCetiWorker", pr(comments={"nodes": [comment("alice", "2026-12-01T12:00:00Z", "Reviewed `abc`. One issue remains.")]}), CFG)
        p["group"] = None
        p["action"] = tracker.action(p)
        self.assertEqual((p["turn"]["who"], p["turn"]["on"], p["action"]["do"]), ("reviewer", ["alice"], "re_review"))
        q = tracker.queues([p])
        self.assertEqual(([i["number"] for i in q["alice"]["waiting_on_you"]], q["alice"]["yours_waiting_on_others"]), ([7], []))

    def test_an_approval_of_the_head_settles_the_authors_own_ai_review(self):
        # an AI review from the author's account asked, the author answered, and Carol then approved the head
        history = dict(comments={"nodes": [comment("alice", "2026-12-03T00:00:00Z", ":robot: Review at `abc`. **1. The CLI trusts any poster.**"),
                                           comment("alice", "2026-12-03T01:00:00Z", ":robot: Since the review at `abc`: 1. The CLI takes a board only from a signer.")]})
        t = self.turn(**history)
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["alice"]), "without the approval it waits on the AI review's account")
        t = self.turn(**history, reviews={"nodes": [review("carol", "2026-12-03T02:00:00Z", "APPROVED")]})
        self.assertEqual((t["who"], t["reason"]), ("review", "approved, not merged"))
        # an approval given before the AI review asked does not
        t = self.turn(**history, reviews={"nodes": [review("carol", "2026-12-02T23:00:00Z", "APPROVED")]})
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["alice"]))

    def test_another_reviewers_approval_does_not_hide_an_unanswered_request(self):
        t = self.turn(comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z", "Please fix this bug.")]},
                      reviews={"nodes": [review("carol", "2026-12-03T01:00:00Z", "APPROVED")]})
        self.assertEqual((t["who"], t["reason"], t["approved_by"]), ("author", "comment by bob", ["carol"]))
        t = self.turn(reviewDecision="CHANGES_REQUESTED", reviews={"nodes": [
            review("bob", "2026-12-03T00:00:00Z", "CHANGES_REQUESTED", body="One finding."), review("carol", "2026-12-03T01:00:00Z", "APPROVED")]})
        self.assertEqual((t["who"], t["reason"]), ("author", "changes requested by bob"))

    def test_a_standing_changes_request_outlives_the_reviews_that_were_read(self):
        # Bob asked for changes long ago; 29 inline replies by the author and Carol's approval of the
        # head later, his review is no longer among the last 30, but GitHub still counts it.
        tail = [review("alice", f"2026-12-02T00:{i:02d}:00Z", "COMMENTED") for i in range(29)] + [review("carol", "2026-12-03T00:00:00Z", "APPROVED")]
        standing = {"nodes": [review("bob", "2026-12-01T00:00:00Z", "CHANGES_REQUESTED", "a" * 40), review("carol", "2026-12-03T00:00:00Z", "APPROVED")]}
        p = pr(reviewDecision="CHANGES_REQUESTED", reviews={"nodes": tail}, latestOpinionatedReviews=standing)
        s = tracker.summarize("TauCetiWorker", p, CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["changes_requested_by"], s["turn"]["on"], s["ready"], s["action"]["do"]), (["bob"], ["bob"], False, "re_review"))
        self.assertTrue(s["action"]["links"]["compare"].endswith(f"{'a' * 40}..{HEAD}"))

    def test_review_still_required_after_an_approval_is_neither_a_merge_nor_a_wait(self):
        p = pr(reviewDecision="REVIEW_REQUIRED", reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "APPROVED")]})
        s = tracker.summarize("TauCetiWorker", p, CFG)
        s["group"] = None
        s["action"] = tracker.action(s)
        self.assertEqual((s["ci"]["state"], s["ready"], s["turn"]["reason"], s["action"]["do"]), ("green", False, "approved, more review required", "further_review"))
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            tracker.write_queues(Path(d), {"generated_at": "2026-12-04T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [s]}, "https://example.org/")
            q = json.loads((Path(d) / "infra/unreviewed.json").read_text())
            self.assertEqual(([i["number"] for i in q["further_review"]], q["first_review"], q["merge"]), ([7], [], []))
        # with no review at all it is a first review, and not ready to merge either
        s = tracker.summarize("TauCetiWorker", pr(reviewDecision="REVIEW_REQUIRED"), CFG)
        self.assertEqual((s["ready"], tracker.action(s)["do"]), (False, "first_review"))

    def test_githubs_changes_requested_alone_stops_a_merge(self):
        p = pr(reviewDecision="CHANGES_REQUESTED", reviews={"nodes": [review("carol", "2026-12-03T00:00:00Z", "APPROVED")]})
        s = tracker.summarize("TauCetiWorker", p, CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["ready"], s["turn"]["who"]), (False, "reviewer"))
        self.assertNotEqual(s["action"]["do"], "merge")

    SCOPE = dict(CFG, approval_checks={"TauCeti": {"scope": r"scope approval|restricted paths (?:require|need)"}},
                 ignored_checks={"TauCeti": ["cleanup", "reconcile"]})

    @staticmethod
    def statuses(scope, description, *runs):
        """Check runs as `checks()` gives them, plus a `scope` commit status with this state and description."""
        c = checks(*runs)
        c["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"].append(
            {"__typename": "StatusContext", "context": "scope", "state": scope, "description": description, "createdAt": "2026-12-02T00:02:00Z"})
        return c

    def test_an_approval_check_is_not_a_failing_test(self):
        cfg = self.SCOPE
        waiting = self.statuses("FAILURE", "no valid current bors scope approval", ("build", "SUCCESS"), ("cleanup", "CANCELLED"), ("reconcile", "CANCELLED"))
        s = tracker.summarize("TauCeti", pr(commits=waiting), cfg)
        s["action"] = tracker.action(s)
        self.assertEqual(s["ci"], {"state": "green", "failing": [], "incomplete": [], "flaky": [], "approval": ["scope"],
                                   "pending": [], "optional": [], "unapproved": []})
        self.assertEqual((s["turn"]["who"], s["turn"]["on"], s["turn"]["reason"], s["ready"], s["action"]["do"]),
                         ("review", [], "needs a maintainer's approval (scope)", False, "maintainer_approval"))
        for words in ("restricted paths require fresh native administrator approval; legacy bors approval is not source authority",
                      "restricted paths need an administrator's admin merge; ordinary automation cannot merge this PR"):
            self.assertEqual(tracker.checks(pr(commits=self.statuses("FAILURE", words, ("build", "SUCCESS"))), cfg, "TauCeti")["approval"], ["scope"], words)
        # once a maintainer has approved, scope passes and it is an ordinary pull request again
        ok = self.statuses("SUCCESS", "restricted paths approved by a repository admin through bors; other scope guards passed", ("build", "SUCCESS"))
        s = tracker.summarize("TauCeti", pr(commits=ok), cfg)
        self.assertEqual((s["ci"]["approval"], s["ready"], tracker.action(s)["do"]), ([], True, "first_review"))
        # a real failure still comes first, and so does a question to the author
        s = tracker.summarize("TauCeti", pr(commits=self.statuses("FAILURE", "no valid current bors scope approval", ("build", "FAILURE"))), cfg)
        self.assertEqual(s["turn"]["reason"], "failing check: build")
        s = tracker.summarize("TauCeti", pr(commits=waiting, comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z")]}), cfg)
        self.assertEqual(s["turn"]["reason"], "comment by bob")
        # the same names mean nothing special in another repository
        s = tracker.summarize("TauCetiWorker", pr(commits=waiting), cfg)
        self.assertEqual((s["ci"]["state"], s["ci"]["failing"]), ("failing", ["scope"]))

    def test_a_scope_failure_that_no_approval_waives_is_a_failing_check(self):
        for words in ("adds binary or non-UTF-8 content, an executable .lean file, an LFS pointer, a submodule or a diff-hiding .gitattributes; see the run",
                      "a newly added .lean file exceeds 1250 lines — split it (existing files may grow to 1500)",
                      "trusted scope guard did not complete — re-run pr-build", "", None):
            s = tracker.summarize("TauCeti", pr(commits=self.statuses("FAILURE", words, ("build", "SUCCESS"))), self.SCOPE)
            s["action"] = tracker.action(s)
            self.assertEqual((s["ci"]["state"], s["ci"]["failing"], s["ci"]["approval"], s["turn"]["who"], s["action"]["do"]),
                             ("failing", ["scope"], [], "author", "fix_checks"), words)

    def test_the_roadmap_auto_merge_job_is_housekeeping(self):
        # `enable` fails on any change to a workflow file, which the App may not touch: a human merges it
        s = tracker.summarize("TauCetiRoadmap", pr(commits=checks(("enable", "FAILURE"), ("build", "SUCCESS"))), CFG)
        self.assertEqual((s["ci"]["state"], s["turn"]["who"]), ("green", "review"))

    def test_only_success_skipped_and_neutral_pass(self):
        for verdict in ("CANCELLED", "STALE"):
            p = pr(commits=checks(("test", verdict)), reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "APPROVED")]})
            s = tracker.summarize("TauCetiWorker", p, CFG)
            self.assertEqual((s["ci"]["state"], s["ready"], s["turn"]["reason"]), ("incomplete", False, "check cancelled or stale: test"), verdict)
        p = pr(commits=checks(("test", "ACTION_REQUIRED")))
        self.assertEqual(tracker.checks(p, CFG)["state"], "failing")
        p = pr(commits=checks(("a", "SKIPPED"), ("b", "NEUTRAL"), ("c", "SUCCESS")))
        self.assertEqual(tracker.checks(p, CFG)["state"], "green")

    def test_an_inline_only_review_keeps_its_reviewer_when_the_author_replies(self):
        thread = {"isResolved": False, "isOutdated": False,
                  "opening": {"nodes": [dict(comment("bob", "2026-12-03T00:00:00Z", "This loses the lock."), url="t1")]},
                  "comments": {"nodes": [dict(comment("alice", "2026-12-03T01:00:00Z", "Fixed in abc."), url="t2")]}}
        t = self.turn(reviews={"nodes": [review("bob", "2026-12-03T00:00:05Z", "COMMENTED", body=""), review("alice", "2026-12-03T01:00:00Z", "COMMENTED", body="")]},
                      reviewThreads={"nodes": [thread]})
        self.assertEqual((t["who"], t["on"]), ("reviewer", ["bob"]))
        # and before the author answers, it is the author's
        thread["comments"] = thread["opening"]
        t = self.turn(reviews={"nodes": [review("bob", "2026-12-03T00:00:05Z", "COMMENTED", body="")]}, reviewThreads={"nodes": [thread]})
        self.assertEqual((t["who"], t["on"]), ("author", ["alice"]))


class Classify(unittest.TestCase):
    def test_a_file_outside_the_trees_makes_it_infrastructure(self):
        self.assertTrue(tracker.outside(["TauCeti/A.lean", ".github/workflows/ci.yml"], ["TauCeti/"]))
        self.assertFalse(tracker.outside(["TauCeti/A.lean", "TauCeti/B.lean"], ["TauCeti/"]))
        self.assertFalse(tracker.outside([], ["TauCeti/"]))

    def test_goal_files_are_not_infrastructure_and_the_scripts_that_read_them_are(self):
        trees = next(r for r in CFG["repos"] if r["name"] == "TauCetiRoadmap")["outside"]
        edit = ["TauCetiRoadmap/QuantumEnvelopingAlgebras/README.md", "goals/fingerprint-changes/QuantumEnvelopingAlgebras-page-locators.toml"]
        goal = ["goals/GRH.toml", "goals/GRH-items.md", "goals/DIAGNOSTICS.md", "goals/README.md", "umbrellas/GRH-targets.md"]
        self.assertFalse(tracker.outside(edit, trees))
        self.assertFalse(tracker.outside(goal, trees))
        self.assertTrue(tracker.outside(goal + [".github/scripts/gen_goals.py"], trees))

    def test_a_new_roadmaps_own_index_entries_are_not_infrastructure(self):
        rules = next(r for r in CFG["repos"] if r["name"] == "TauCetiRoadmap")["index_entries"]
        readme = "@@ -32,6 +32,7 @@ intro\n - [Global quadratic forms](TauCetiRoadmap/GlobalQuadraticForms/README.md)\n+- [Gorenstein homological algebra](TauCetiRoadmap/GorensteinHomologicalAlgebra/README.md)\n - [Heegaard Floer](TauCetiRoadmap/HeegaardFloer/README.md)"
        form = "@@ -35,6 +35,7 @@ body:\n         - GlobalQuadraticForms\n+        - GorensteinHomologicalAlgebra\n         - HeegaardFloer"
        self.assertTrue(tracker.index_only({"README.md": readme}, rules))
        self.assertTrue(tracker.index_only({"README.md": readme, ".github/ISSUE_TEMPLATE/1-intention.yml": form, ".github/ISSUE_TEMPLATE/2-roadmap-issue.yml": form}, rules))

    def test_any_other_change_to_those_files_is_infrastructure(self):
        rules = next(r for r in CFG["repos"] if r["name"] == "TauCetiRoadmap")["index_entries"]
        prose = "@@ -80,3 +80,4 @@\n ## Building\n+Fetch Tau Ceti's cache first: `lake cache get`.\n lake build"
        entry = "@@ -1 +1,2 @@\n+- [A](TauCetiRoadmap/A/README.md)"
        self.assertFalse(tracker.index_only({"README.md": prose}, rules))
        self.assertFalse(tracker.index_only({"README.md": entry + "\n+and a sentence"}, rules))
        self.assertFalse(tracker.index_only({"README.md": entry, "CONTRIBUTING.md": prose}, rules))
        self.assertFalse(tracker.index_only({"README.md": None}, rules), "a diff GitHub did not send is not judged")
        self.assertFalse(tracker.index_only({".github/ISSUE_TEMPLATE/1-intention.yml": "@@ -1 +1,2 @@\n+  description: claim it when it opens"}, rules))
        self.assertFalse(tracker.index_only({}, rules))

    def test_stacks_and_references_are_read_from_the_description(self):
        deps, refs = tracker.references("Stacked on #169, which is stacked on #163. The worker side is TauCetiProject/TauCetiWorker#679; "
                                        "see https://github.com/TauCetiProject/TauCetiProgress/pull/57.", "TauCetiFleet")
        self.assertEqual(deps, ["TauCetiFleet#169", "TauCetiFleet#163"])
        self.assertEqual(refs, ["TauCetiFleet#169", "TauCetiFleet#163", "TauCetiWorker#679", "TauCetiProgress#57"])

    def test_waits_on_and_needs_in_prose_are_not_a_stack(self):
        body = ("**3. An answered draft waits on whoever asked.** A draft was always its author's (TauCetiWorker#877).\n"
                "Worker CI needs this on Tools main, see #455.")
        self.assertEqual(tracker.references(body, "TauCetiWebsite")[0], [])
        self.assertEqual(tracker.references("**Stacked on #12.** Unrelated: #13.", "TauCetiFleet")[0], ["TauCetiFleet#12"])

    def test_a_dependency_written_as_a_url_or_a_link_is_read(self):
        url = "https://github.com/TauCetiProject/TauCetiWorker/pull/792"
        self.assertEqual(tracker.references(f"Stacked on {url}. Unrelated: #5.", "TauCetiWorker")[0], ["TauCetiWorker#792"])
        self.assertEqual(tracker.references(f"Depends on [#792]({url}) and on #12.\nSee #9.", "TauCetiFleet")[0], ["TauCetiWorker#792", "TauCetiFleet#12"])
        self.assertEqual(tracker.references(f"Stacked on {url}", "TauCetiWorker")[0], ["TauCetiWorker#792"])

    def test_a_stacked_pull_request_is_asked_about_again_when_its_parent_merges(self):
        before = {"number": 4, "headRefOid": HEAD, "baseRefName": "main", "commits": {"totalCount": 2}}
        after = dict(before, commits={"totalCount": 1})   # the parent's commit is on main now; head and target did not move
        self.assertNotEqual(tracker.comparison(before), tracker.comparison(after))
        self.assertEqual(tracker.comparison(before), tracker.comparison(dict(before)), "an unrelated merge to main changes nothing")


class Queues(unittest.TestCase):
    def summary(self, number=7, **over):
        p = tracker.summarize("TauCetiWorker", pr(number=number, url=f"https://github.com/TauCetiProject/TauCetiWorker/pull/{number}", **over), CFG)
        p["group"] = None
        p["action"] = tracker.action(p)
        return p

    def test_a_reviewer_due_another_look_gets_what_changed_since_their_review(self):
        p = self.summary(reviewDecision="CHANGES_REQUESTED", reviews={"nodes": [review("bob", "2026-12-01T12:00:00Z", "CHANGES_REQUESTED", "a" * 40, "One finding.")]})
        self.assertEqual(p["action"]["do"], "re_review")
        self.assertEqual(p["action"]["links"]["compare"], f"https://github.com/TauCetiProject/TauCetiWorker/compare/{'a' * 40}..{HEAD}",
                         "two dots: tip to tip, which a rewritten history needs")

    def test_each_awaited_reviewer_gets_the_comparison_from_their_own_review(self):
        p = self.summary(reviews={"nodes": [review("carol", "2026-12-01T10:00:00Z", "APPROVED", "a" * 40), review("bob", "2026-12-01T12:00:00Z", "APPROVED", "c" * 40)]})
        self.assertEqual(p["turn"]["on"], ["bob", "carol"])
        q = tracker.queues([p])
        base = "https://github.com/TauCetiProject/TauCetiWorker/compare/"
        self.assertEqual(q["bob"]["waiting_on_you"][0]["action"]["links"]["compare"], f"{base}{'c' * 40}..{HEAD}")
        self.assertEqual(q["carol"]["waiting_on_you"][0]["action"]["links"]["compare"], f"{base}{'a' * 40}..{HEAD}")

    def test_an_approved_pull_request_whose_checks_run_is_not_offered_for_a_first_review(self):
        running = {"nodes": [{"commit": {"committedDate": "2026-12-02T00:00:00Z", "statusCheckRollup": {"contexts": {"nodes": [
            {"__typename": "CheckRun", "name": "test", "conclusion": None, "status": "IN_PROGRESS", "startedAt": "2026-12-02T00:01:00Z"}]}}}}]}
        none = {"nodes": [{"commit": {"committedDate": "2026-12-02T00:00:00Z", "statusCheckRollup": None}}]}
        for commits in (running, none):
            p = self.summary(commits=commits, reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "APPROVED")]})
            self.assertEqual((p["turn"]["reason"], p["ready"], p["action"]["do"]), ("approved, not merged", False, "wait_for_checks"))
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            result = {"generated_at": "2026-12-04T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [p]}
            tracker.write_queues(Path(d), result, "https://example.org/")
            self.assertEqual(json.loads((Path(d) / "infra/unreviewed.json").read_text())["first_review"], [])

    def test_a_stale_approval_asks_for_a_new_one(self):
        self.assertEqual(self.summary(reviews={"nodes": [review("bob", "2026-12-01T12:00:00Z", "APPROVED", "a" * 40)]})["action"]["do"], "re_approve")

    def test_the_authors_actions(self):
        self.assertEqual(self.summary(isDraft=True)["action"]["do"], "finish_draft")
        self.assertEqual(self.summary(mergeable="CONFLICTING")["action"]["do"], "fix_conflict")
        self.assertEqual(self.summary(commits=checks(("lint", "FAILURE")))["action"]["do"], "fix_checks")
        p = self.summary(comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z")]})
        self.assertEqual((p["action"]["do"], p["action"]["links"]["event"]), ("answer", "u"))

    def test_unreviewed_and_approved(self):
        self.assertEqual(self.summary()["action"]["do"], "first_review")
        self.assertEqual(self.summary(reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "APPROVED")]})["action"]["do"], "merge")

    def test_each_person_gets_what_waits_on_them_and_their_own_that_wait_on_others(self):
        asked = self.summary(1, comments={"nodes": [comment("bob", "2026-12-03T00:00:00Z")]})
        again = self.summary(2, reviewDecision="CHANGES_REQUESTED", reviews={"nodes": [review("bob", "2026-12-01T12:00:00Z", "CHANGES_REQUESTED", "a" * 40, "x")]})
        fresh = self.summary(3)
        q = tracker.queues([asked, again, fresh])
        self.assertEqual([i["number"] for i in q["alice"]["waiting_on_you"]], [1])
        self.assertEqual([(i["number"], i["waits_on"]) for i in q["alice"]["yours_waiting_on_others"]], [(2, ["bob"]), (3, ["first review"])])
        self.assertEqual([i["number"] for i in q["bob"]["waiting_on_you"]], [2])


class GitHubStandIn:
    """build() against a stand-in for GitHub: `repos` maps a repository to its pull-request nodes."""

    def run_build(self, repos, cache, cfg, fail=(), asked=None, notes=None, fail_call=None, **how):
        """`fail`: repositories whose every request fails; `fail_call`: the number of the one request
        of the run (counting from 1) that fails."""
        calls = [0]

        def graphql(query, owner=None, name=None, after=None, **_):
            calls[0] += 1
            if name in fail or calls[0] == fail_call:
                raise RuntimeError("no answer")
            nodes = repos[name]
            if asked is not None and "reviewThreads" in query:
                asked.extend(int(n) for n in re.findall(r"p(\d+): pullRequest", query))
            if "files(first" in query and "p" in query and "pullRequest(number" in query and "reviewThreads" not in query:
                return {"repository": {f"p{n['number']}": {"files": {"totalCount": len(n["_files"]), "nodes": [{"path": f} for f in n["_files"]]}} for n in nodes}}
            if "pullRequest(number" in query:
                return {"repository": {f"p{n['number']}": n for n in nodes if f"p{n['number']}:" in query}}
            want_open = "states: OPEN" in query
            return {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None},   # newest update first, as asked
                                                    "nodes": sorted((n for n in nodes if (n["state"] == "OPEN") == want_open), key=lambda n: n["updatedAt"], reverse=True)}}}
        real = tracker.graphql
        tracker.graphql = graphql
        try:
            return tracker.build(cfg, notes or {}, cache, **how)
        finally:
            tracker.graphql = real

    def node(self, number, files=(), **over):
        over.setdefault("baseRefName", "main")
        n = pr(number=number, url=f"https://github.com/o/r/pull/{number}", _files=list(files), **{k: v for k, v in over.items() if k != "commit_count"})
        n["commits"] = dict(n["commits"], totalCount=over.get("commit_count", 1))
        return n

    CFG_ONE = dict(CFG, owner="o", repos=[{"name": "Plain"}], pins=[])
    CFG_MIXED = dict(CFG, owner="o", repos=[{"name": "Mixed", "outside": ["Lib/"]}], pins=[])
    SOON = "2999-01-01T00:00:00Z"   # after any cutoff


class Build(GitHubStandIn, unittest.TestCase):
    def test_two_pull_requests_from_one_head_are_classified_apart(self):
        a = self.node(1, ["Lib/A.lean"])
        b = self.node(2, ["scripts/tool.py"], baseRefName="feature")
        out = self.run_build({"Mixed": [a, b]}, {}, self.CFG_MIXED)
        self.assertEqual([p["number"] for p in out["prs"]], [2])
        self.assertNotEqual(tracker.comparison(a), tracker.comparison(b))
        self.assertNotEqual(tracker.comparison(a), tracker.comparison(dict(a, baseRefName="other")), "a retargeted pull request is asked about again")

    def test_a_child_stops_being_infrastructure_when_its_parent_merges(self):
        cache = {}
        child = self.node(4, [".github/tool.py", "Lib/A.lean"], commit_count=2)
        self.assertEqual([p["number"] for p in self.run_build({"Mixed": [child]}, cache, self.CFG_MIXED)["prs"]], [4])
        # the parent lands: same head, same target, but the parent's file is no longer in the diff
        child = self.node(4, ["Lib/A.lean"], commit_count=1)
        self.assertEqual(self.run_build({"Mixed": [child]}, cache, self.CFG_MIXED)["prs"], [])

    def test_a_diff_of_the_same_size_is_still_a_different_comparison(self):
        # The parent changed a line in each of .github/tool.py and Lib/A.lean; the child restores the
        # first. Before the parent merges the child's diff is Lib/A.lean (+1 -1); after, it is
        # .github/tool.py (+1 -1): one file, one line each way, both times.
        cache = {}
        child = self.node(4, ["Lib/A.lean"], commit_count=2)
        self.assertEqual(self.run_build({"Mixed": [child]}, cache, self.CFG_MIXED)["prs"], [])
        child = self.node(4, [".github/tool.py"], commit_count=1)
        self.assertEqual([p["number"] for p in self.run_build({"Mixed": [child]}, cache, self.CFG_MIXED)["prs"]], [4])

    def test_a_cold_run_finds_what_merged_in_a_mixed_repository(self):
        merged = self.node(5, [".github/workflows/ci.yml"], state="MERGED", mergedAt=self.SOON, closedAt=self.SOON, updatedAt=self.SOON)
        library = self.node(6, ["Lib/B.lean"], state="MERGED", mergedAt=self.SOON, closedAt=self.SOON, updatedAt=self.SOON)
        out = self.run_build({"Mixed": [merged, library]}, {}, self.CFG_MIXED)
        self.assertEqual([(r["number"], r["outcome"]) for r in out["resolved"]], [(5, "merged")])

    def test_a_warm_run_keeps_what_an_earlier_run_found_closed(self):
        merged = self.node(5, [".github/workflows/ci.yml"], state="MERGED", mergedAt=self.SOON, closedAt=self.SOON, updatedAt=self.SOON)
        cache = {}
        self.run_build({"Mixed": [merged]}, cache, self.CFG_MIXED)
        # the next run lists only what was updated since the last one: GitHub no longer returns #5
        out = self.run_build({"Mixed": []}, cache, self.CFG_MIXED)
        self.assertEqual([r["number"] for r in out["resolved"]], [5])

    def test_a_hidden_pull_request_is_named_in_the_snapshot_and_kept_in_the_cache(self):
        real, cache = tracker.graphql, {}
        notes = {"groups": [], "prs": {"Plain#3": {"hidden": True, "why": "A roadmap"}}}
        nodes = [self.node(3), self.node(4)]

        def graphql(query, owner=None, name=None, after=None):
            if "pullRequest(number" in query:
                return {"repository": {f"p{n['number']}": n for n in nodes if f"p{n['number']}:" in query}}
            want_open = "states: OPEN" in query
            return {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes if want_open else []}}}
        tracker.graphql = graphql
        try:
            out = tracker.build(self.CFG_ONE, notes, cache)
        finally:
            tracker.graphql = real
        self.assertEqual(([p["id"] for p in out["prs"]], [(h["id"], h["why"]) for h in out["hidden"]]), (["Plain#4"], [("Plain#3", "A roadmap")]))
        self.assertEqual(sorted(p["id"] for p in cache["prs"]), ["Plain#3", "Plain#4"], "a failed read next time still knows it is open")
        json.dumps(out, allow_nan=False)

    def test_a_repository_the_configuration_drops_is_forgotten(self):
        # Its closed ones are not published under a list of repositories without it, and when it is
        # listed again and cannot be read it has no last read: that read's rows left the cache with it.
        both = dict(CFG, owner="o", repos=[{"name": "Plain"}, {"name": "Other"}])
        merged = self.node(9, state="MERGED", mergedAt=self.SOON, closedAt=self.SOON, updatedAt=self.SOON)
        repos, cache = {"Plain": [self.node(3), merged], "Other": [self.node(4)]}, {}
        first = self.run_build(repos, cache, both)
        self.assertEqual(([p["id"] for p in first["prs"]], [r["id"] for r in first["resolved"]]), (["Other#4", "Plain#3"], ["Plain#9"]))
        without = self.run_build(repos, cache, dict(both, repos=[{"name": "Other"}]))
        self.assertEqual((without["repos"], [p["id"] for p in without["prs"]], without["resolved"], sorted(without["collected"])), (["Other"], ["Other#4"], [], ["Other"]))
        again = self.run_build(repos, cache, both, fail=["Plain"])
        self.assertEqual((again["failed"], again["collected"].get("Plain"), [p["id"] for p in again["prs"]], again["resolved"]), (["Plain"], None, ["Other#4"], []))
        self.assertEqual(tracker.completeness(again)["failed"], [{"repo": "Plain", "last_read": None}])

    def test_a_reopened_pull_request_leaves_the_closed_list(self):
        cache = {"resolved": [{"id": "Plain#3", "repo": "Plain", "number": 3, "at": self.SOON, "outcome": "closed", "title": "t", "url": "u", "author": "alice"}]}
        out = self.run_build({"Plain": [self.node(3)]}, cache, self.CFG_ONE)
        self.assertEqual(([p["id"] for p in out["prs"]], out["resolved"]), (["Plain#3"], []))

    def test_a_failed_read_is_said_in_every_file(self):
        import tempfile
        cache = {}
        first = self.run_build({"Plain": [self.node(3)]}, cache, self.CFG_ONE)
        read_at = first["collected"]["Plain"]
        later = self.run_build({"Plain": []}, cache, self.CFG_ONE, fail=["Plain"])
        later["generated_at"] = "2999-06-01T00:00:00Z"
        self.assertEqual((later["failed"], [p["id"] for p in later["prs"]], later["collected"]["Plain"]), (["Plain"], ["Plain#3"], read_at))
        with tempfile.TemporaryDirectory() as d:
            tracker.write_queues(Path(d), later, "https://example.org/")
            q = json.loads((Path(d) / "infra/alice.json").read_text())
            self.assertEqual((q["complete"], q["failed"]), (False, [{"repo": "Plain", "last_read": read_at}]))
            self.assertIn("**Incomplete.**", (Path(d) / "infra/alice.md").read_text())
            self.assertIn(read_at, (Path(d) / "infra/unreviewed.md").read_text())
            self.assertFalse(json.loads((Path(d) / "infra/index.json").read_text())["complete"])
        cold = self.run_build({"Plain": []}, {}, self.CFG_ONE, fail=["Plain"])
        self.assertEqual(tracker.completeness(cold)["failed"], [{"repo": "Plain", "last_read": None}])

    # TauCetiPlain#3 <- #4 <- #6, as the descriptions say and the commits show, and #3 pushed to since
    # #4 was made on it; TauCetiOther#9 says it is stacked on TauCetiPlain#3.
    def stack(self, closed=()):
        def node(n, commits, body=""):
            return self.node(n, headRefOid=commits[-1] * 40, body=body, history={"totalCount": len(commits), "nodes": [commit(c * 40, "2026-12-01T00:00:00Z") for c in commits]},
                             **({"state": "CLOSED", "closedAt": self.SOON, "updatedAt": self.SOON} if n in closed else {}))
        return {"TauCetiPlain": [node(3, "abc"), node(4, "abd", "Stacked on #3."), node(6, "abde", "Stacked on #4.")],
                "TauCetiOther": [node(9, "x", "Stacked on TauCetiPlain#3.")]}

    def test_the_snapshot_says_what_hidden_pull_requests_are_stacked_on(self):
        # The page shows rows of several runs under the newest annotations, so it needs what each pull
        # request is stacked on before anything was hidden: the rows' own lists name only the rows shown.
        cfg = dict(CFG, owner="o", repos=[{"name": "TauCetiPlain"}, {"name": "TauCetiOther"}])
        ids = ["TauCetiPlain#3", "TauCetiPlain#4", "TauCetiPlain#6", "TauCetiOther#9"]
        hides = [{i for i, keep in zip(ids, mask) if keep} for mask in itertools.product([0, 1], repeat=4)]
        outs = [self.run_build(self.stack(), {}, cfg, notes={"prs": {i: {"hidden": True} for i in h}}) for h in hides]
        self.assertEqual(outs[0]["schema"], 2)
        self.assertEqual(outs[0]["stacking"], {"TauCetiPlain#4": {"stacked_on": ["TauCetiPlain#3"], "behind": ["TauCetiPlain#3"]}, "TauCetiPlain#6": {"stacked_on": ["TauCetiPlain#4"], "behind": []},
                                               "TauCetiOther#9": {"stacked_on": ["TauCetiPlain#3"], "behind": []}})
        self.assertTrue(all(o["stacking"] == outs[0]["stacking"] for o in outs), "what is hidden changes nothing in it")
        # Cut to the rows shown, as the page does under whatever annotations it has, it is what a run
        # under those annotations publishes, from the facts of a run under any other.
        for facts in outs:
            for out in outs:
                shown = {p["id"] for p in out["prs"]}
                self.assertEqual({p["id"]: (p["stacked_on"], p["behind"], p["dependents"]) for p in out["prs"]}, among(facts["stacking"], shown))

    def test_a_declared_stack_on_a_pull_request_this_read_has_closed_is_kept(self):
        # Whether TauCetiPlain#3 is open is for the read of TauCetiPlain to say: the page may hold a later
        # one of it than the run that read TauCetiOther did. Only the rows' own lists leave it out.
        cfg = dict(CFG, owner="o", repos=[{"name": "TauCetiPlain"}, {"name": "TauCetiOther"}])
        out = self.run_build(self.stack(closed=(3,)), {}, cfg)
        self.assertEqual((out["stacking"]["TauCetiOther#9"], [p["stacked_on"] for p in out["prs"] if p["id"] == "TauCetiOther#9"]), ({"stacked_on": ["TauCetiPlain#3"], "behind": []}, [[]]))

    def test_a_read_carried_under_newer_annotations_says_what_it_said(self):
        # The review's case: #3 hidden when Plain was read; the next run cannot read Plain and #3 is no
        # longer hidden. Both copies say the same of the read: the page, holding the first, shows #4 behind #3.
        cfg, cache = dict(CFG, owner="o", repos=[{"name": "TauCetiPlain"}, {"name": "TauCetiOther"}]), {}
        first = self.run_build(self.stack(), cache, cfg, notes={"prs": {"TauCetiPlain#3": {"hidden": True}}})
        later = self.run_build(self.stack(), cache, cfg, fail=["TauCetiPlain"])
        self.assertEqual((later["failed"], later["collected"]["TauCetiPlain"]), (["TauCetiPlain"], first["collected"]["TauCetiPlain"]))
        self.assertEqual(([p["stacked_on"] for p in first["prs"] if p["id"] == "TauCetiPlain#4"], first["stacking"]), ([[]], later["stacking"]))
        self.assertEqual({p["id"]: (p["stacked_on"], p["behind"], p["dependents"]) for p in later["prs"]}, among(first["stacking"], {p["id"] for p in later["prs"]}))


def commit(oid, at, *parents):
    return {"commit": {"oid": oid, "committedDate": at, "parents": {"totalCount": len(parents), "nodes": [{"oid": p} for p in parents][:2]}}}


def run(name, conclusion, status="COMPLETED", required=False):
    return {"__typename": "CheckRun", "name": name, "conclusion": conclusion, "status": status, "startedAt": "2026-12-02T00:01:00Z", "isRequired": required}


def head_checks(*nodes, total=None, state=None, suites=()):
    return {"nodes": [{"commit": {"committedDate": "2026-12-02T00:00:00Z", "checkSuites": {"nodes": list(suites)},
                                  "statusCheckRollup": {"state": state, "contexts": {"totalCount": total or len(nodes), "nodes": list(nodes)}}}}]}


class ChecksThatSayNothing(unittest.TestCase):
    """Problems found in a day's use of the page; each case is a pull request as GitHub reported it on 2026-12-08."""

    WORKER = [run("changes", "SUCCESS", required=True), run("lint", "SUCCESS", required=True), run("test (portable)", "SUCCESS", required=True),
              run("docker", "SUCCESS"), run("prices", "SUCCESS")]

    def test_a_check_the_repository_does_not_require_and_that_never_ran_counts_for_nothing(self):
        # TauCetiWorker#671: macos-live-use waits for a runner nobody provides, and is cancelled or left queued.
        for never_ran in (run("macos-live-use", "CANCELLED"), run("macos-live-use", None, status="QUEUED")):
            ci = tracker.checks(pr(commits=head_checks(*self.WORKER, never_ran)), CFG, "TauCetiWorker")
            self.assertEqual((ci["state"], ci["incomplete"], ci["pending"], ci["optional"]), ("green", [], [], ["macos-live-use"]))
        s = tracker.summarize("TauCetiWorker", pr(commits=head_checks(*self.WORKER, run("macos-live-use", "CANCELLED"))), CFG)
        self.assertEqual((s["turn"]["reason"], s["ready"]), ("no review yet", True))

    def test_a_check_that_is_not_required_still_fails_and_still_runs(self):
        ci = tracker.checks(pr(commits=head_checks(*self.WORKER, run("docker", "FAILURE"))), CFG, "TauCetiWorker")
        self.assertEqual((ci["state"], ci["failing"]), ("failing", ["docker"]))
        ci = tracker.checks(pr(commits=head_checks(*self.WORKER, run("macos-live-use", None, status="IN_PROGRESS"))), CFG, "TauCetiWorker")
        self.assertEqual((ci["state"], ci["pending"]), ("running", ["macos-live-use"]))

    def test_where_nothing_is_required_a_cancelled_check_is_still_incomplete(self):
        ci = tracker.checks(pr(commits=head_checks(run("site", "CANCELLED"), run("tests", "SUCCESS"))), CFG, "TauCetiWebsite")
        self.assertEqual((ci["state"], ci["incomplete"], ci["optional"]), ("incomplete", ["site"], []))

    def test_a_forks_workflows_waiting_for_a_maintainer_are_not_no_checks(self):
        # kim-em/bubble#341, TauCetiWorker#1209: no check at all, one suite that GitHub holds back.
        held = {"createdAt": "2026-12-08T16:39:39Z", "conclusion": "ACTION_REQUIRED", "workflowRun": {"workflow": {"name": "CI"}}}
        p = pr(commits=head_checks(suites=[held]), reviews={"nodes": [review("carol", "2026-12-02T03:00:00Z", "APPROVED")]})
        s = tracker.summarize("kim-em/bubble", p, CFG)
        self.assertEqual((s["ci"]["state"], s["ci"]["unapproved"], s["ready"]), ("awaiting_approval", ["CI"], False))
        self.assertEqual(tracker.action(s)["do"], "approve_run")
        self.assertEqual(tracker.checks(pr(commits=head_checks()), CFG)["state"], "none")

    def test_the_checks_past_the_sixtieth_are_read(self):
        # TauCeti#45521: 66 skipped housekeeping runs came first, and the failing required `build` was the 67th.
        chores = [run(n, "SKIPPED") for n in ("cleanup", "reconcile", "rebuild")] * 22
        build = {"__typename": "StatusContext", "context": "build", "state": "FAILURE", "createdAt": "2026-12-02T00:01:00Z", "description": "", "isRequired": True}
        ci = tracker.checks(pr(commits=head_checks(*chores, build, state="FAILURE")), CFG, "TauCeti")
        self.assertEqual((ci["state"], ci["failing"]), ("failing", ["build"]))
        self.assertIn("contexts(first: 100)", tracker.FIELDS)

    def test_checks_github_did_not_send_are_not_taken_as_passed(self):
        ci = tracker.checks(pr(commits=head_checks(run("test", "SUCCESS"), total=140, state="FAILURE")), CFG)
        self.assertEqual((ci["state"], ci["incomplete"]), ("incomplete", ["139 more checks not read"]))
        self.assertEqual(tracker.checks(pr(commits=head_checks(run("test", "SUCCESS"), total=140, state="SUCCESS")), CFG)["state"], "green")

    def test_unread_checks_while_the_rest_still_run_are_running(self):
        busy = [run(f"job {i}", None, status="IN_PROGRESS") for i in range(100)]
        ci = tracker.checks(pr(commits=head_checks(*busy, total=120, state="PENDING")), CFG)
        self.assertEqual((ci["state"], ci["incomplete"], ci["pending"][0]), ("running", [], "20 more checks not read"))

    def test_a_check_red_on_other_pull_requests_too_is_said_to_be(self):
        # test (portable) failed on TauCetiWorker#677, #679 and #1097 at once, from one flaky test in it.
        rows = [tracker.summarize("TauCetiWorker", pr(number=n, commits=head_checks(run("test (portable)", "FAILURE"), *extra)), CFG)
                for n, extra in ((677, ()), (679, ()), (1097, (run("test (native)", "FAILURE"),)))]
        rows.append(tracker.summarize("TauCetiTools", pr(number=1, commits=head_checks(run("test (portable)", "FAILURE"))), CFG))
        tracker.shared_failures(rows)
        self.assertEqual([r["ci"].get("also_failing") for r in rows], [{"test (portable)": 2}] * 3 + [None])
        self.assertEqual(rows[0]["turn"]["reason"], "failing check: test (portable)", "it is still a failing check")


class MergesOfTheTarget(unittest.TestCase):
    def merged_in(self, **over):
        """TauCetiRoadmap#4174: one commit of work at 18:17, then main merged in again and again."""
        history = {"nodes": [commit("a" * 40, "2026-12-07T18:17:57Z"), commit("c" * 40, "2026-12-07T20:09:10Z"), commit(HEAD, "2026-12-08T14:48:50Z")]}
        tail = {"nodes": [commit("a" * 40, "2026-12-07T18:17:57Z", "0" * 40), commit("c" * 40, "2026-12-07T20:09:10Z", "a" * 40, "1" * 40),
                          commit(HEAD, "2026-12-08T14:48:50Z", "c" * 40, "2" * 40)]}
        commits = {"nodes": [{"commit": {"committedDate": "2026-12-08T14:48:50Z", "statusCheckRollup": {"contexts": {"nodes": [run("check", "SUCCESS")]}}}}]}
        return pr(history=history, tail=tail, commits=commits, **over)

    def test_the_work_is_the_last_commit_that_is_not_a_merge_of_the_target(self):
        self.assertEqual(tracker.worked(self.merged_in()), ("2026-12-07T18:17:57Z", {HEAD, "c" * 40, "a" * 40}))
        self.assertEqual(tracker.worked(pr())[1], {HEAD})

    def test_merging_the_target_does_not_answer_a_comment(self):
        t = tracker.whose_turn(self.merged_in(comments={"nodes": [comment("bob", "2026-12-07T19:00:00Z")]}), CFG)
        self.assertEqual((t["who"], t["reason"]), ("author", "comment by bob"))
        # a comment made before the work is answered by it, as before
        t = tracker.whose_turn(self.merged_in(comments={"nodes": [comment("bob", "2026-12-07T18:00:00Z")]}), CFG)
        self.assertEqual((t["who"], t.get("code_only")), ("reviewer", True))

    def test_a_merge_of_a_stacked_parent_is_work(self):
        # Both parents are the pull request's own commits: the parent's new commits came in with it.
        history = {"nodes": [commit("a" * 40, "2026-12-01T00:00:00Z"), commit("d" * 40, "2026-12-01T12:00:00Z"), commit(HEAD, "2026-12-02T00:00:00Z")]}
        tail = {"nodes": [commit("a" * 40, "2026-12-01T00:00:00Z", "0" * 40), commit("d" * 40, "2026-12-01T12:00:00Z", "0" * 40), commit(HEAD, "2026-12-02T00:00:00Z", "a" * 40, "d" * 40)]}
        self.assertEqual(tracker.worked(pr(history=history, tail=tail))[1], {HEAD})

    def test_a_review_without_findings_of_the_work_still_stands_after_the_merge(self):
        # CBirkbeck: "The default-ID finding in my previous review is resolved at 965a658", before the merges.
        clean = review("CBirkbeck", "2026-12-07T18:25:28Z", "COMMENTED", "a" * 40, "The default-ID finding in my previous review is resolved. No further findings.")
        s = tracker.summarize("TauCetiRoadmap", self.merged_in(reviews={"nodes": [clean]}), CFG)
        self.assertEqual((s["turn"]["who"], s["turn"]["reason"], tracker.action(s)["do"], s.get("merge_of_target")),
                         ("review", "reviewed without findings by CBirkbeck, not approved", "approve", True))
        # the same said in a plain comment, after the work and before the merges
        said = comment("bob", "2026-12-07T19:00:00Z", "Looked at this again: no actionable issues.")
        t = tracker.whose_turn(self.merged_in(comments={"nodes": [said]}), CFG)
        self.assertEqual((t["who"], t["reason"]), ("review", "reviewed without findings by bob, not approved"))
        approved = review("carol", "2026-12-07T19:00:00Z", "APPROVED", "a" * 40)
        self.assertEqual(tracker.whose_turn(self.merged_in(reviews={"nodes": [approved]}), CFG)["stale_approval"], [])
        earlier = review("carol", "2026-12-07T19:00:00Z", "APPROVED", "9" * 40)
        self.assertEqual(tracker.whose_turn(self.merged_in(reviews={"nodes": [earlier]}), CFG)["stale_approval"], ["carol"])

    def test_a_merge_of_an_old_side_branch_past_the_hundred_read_is_work(self):
        # The review's case: a side-branch commit, 101 newer commits, bob approves their tip, then the
        # side branch is merged in. GitHub sends the last hundred commits: the side commit is not among them.
        def at(i):
            return f"2026-12-0{1 + i // 1440}T{i // 60 % 24:02d}:{i % 60:02d}:00Z"
        side, line = "5" * 40, [f"{i:040x}" for i in range(1, 103)]
        nodes = [commit(side, at(0), "0" * 40)] + [commit(c, at(i + 1), line[i - 1] if i else "0" * 40) for i, c in enumerate(line)]
        nodes.append(commit(HEAD, at(200), line[-1], side))
        approval = review("bob", at(150), "APPROVED", line[-1])
        commits = {"nodes": [{"commit": {"committedDate": at(200), "statusCheckRollup": {"contexts": {"nodes": [run("check", "SUCCESS")]}}}}]}
        for history in ({"totalCount": len(nodes), "nodes": nodes[-100:]}, {"totalCount": len(nodes), "nodes": nodes}):
            p = pr(history=history, tail={"nodes": nodes[-12:]}, commits=commits, reviews={"nodes": [approval]}, reviewDecision="APPROVED")
            s = tracker.summarize("TauCetiWorker", p, CFG)
            self.assertEqual((s["turn"]["stale_approval"], tracker.action(s)["do"]), (["bob"], "re_approve"), len(history["nodes"]))
        # The same history with a merge of the target in place of the side branch: shown only when all of it was read.
        nodes[-1] = commit(HEAD, at(200), line[-1], "f" * 40)
        for history, stale in (({"totalCount": len(nodes), "nodes": nodes[-100:]}, ["bob"]), ({"totalCount": len(nodes), "nodes": nodes}, []),
                               ({"nodes": nodes[-100:]}, ["bob"]), ({"nodes": nodes[-99:]}, [])):
            p = pr(history=history, tail={"nodes": nodes[-12:]}, commits=commits, reviews={"nodes": [approval]}, reviewDecision="APPROVED")
            self.assertEqual(tracker.whose_turn(p, CFG)["stale_approval"], stale, history.get("totalCount"))

    def test_a_commit_after_the_work_is_only_ever_a_merge_of_the_target(self):
        """Random histories: the pull request's own line, side branches of its own started anywhere
        on it and merged back, merges of the target (two parents, or three with a side branch too),
        commits dated out of order, and the commits read cut to the last few. Whatever `worked` says,
        no commit it puts at or after the work has the author's work after it: everything the head
        holds and it does not is a merge of the target, or the target's. When all the commits were
        read and the line down from the head is in the last twelve, it finds all of that line; when
        they were not all read, the head is the work."""
        import random
        rng, checked, found = random.Random(5), 0, 0
        for case in range(3000):
            parents, kind, own, n = {}, {}, [], [0]
            tip, target, sides = None, "t" + "0" * 39, []

            def new(k, *ps):
                n[0] += 1
                oid = f"{n[0]:040x}"
                parents[oid], kind[oid] = list(ps), k
                own.append(oid)
                return oid

            def new_target():
                nonlocal target
                n[0] += 1
                target = "f" + f"{n[0]:039x}"
                return target
            tip = new("work", target)
            for _ in range(rng.randint(0, 20)):
                op = rng.choice(["work", "work", "target", "target", "target", "side", "side work", "side merge", "octopus"])
                if op == "work":
                    tip = new("work", tip)
                elif op == "target":
                    tip = new("target", tip, new_target())
                elif op == "side":
                    sides.append(new("work", rng.choice(own)))
                elif op == "side work" and sides:
                    i = rng.randrange(len(sides))
                    sides[i] = new("work", sides[i])
                elif op == "side merge" and sides:
                    tip = new("merge", tip, sides.pop(rng.randrange(len(sides))))
                elif op == "octopus" and sides:
                    tip = new("merge", tip, new_target(), sides.pop(rng.randrange(len(sides))))

            def reach(c):
                out, todo = set(), [c]
                while todo:
                    x = todo.pop()
                    if x in parents and x not in out:
                        out.add(x)
                        todo += parents[x]
                return out
            mine = reach(tip)   # the pull request's commits: its own, reachable from the head
            # GitHub lists them by date; dates are mostly in the order made, some are not
            dated = {c: i * 60 + (rng.choice([0, 0, 0, -1, 1]) * rng.randint(0, 300)) for i, c in enumerate(own)}
            listed = sorted((c for c in own if c in mine), key=lambda c: (dated[c], c))
            at = {c: f"2026-12-01T{dated[c] // 3600 % 24:02d}:{dated[c] // 60 % 60:02d}:{dated[c] % 60:02d}Z" if dated[c] >= 0 else "2026-11-30T23:59:00Z" for c in listed}
            nodes = [commit(c, at[c], *parents[c]) for c in listed]
            read = rng.choice([len(nodes)] * 3 + [rng.randint(1, len(nodes))])
            history = {"totalCount": len(nodes), "nodes": nodes[-read:]}
            p = pr(headRefOid=tip, history=history, tail={"nodes": nodes[-12:]})
            when, after = tracker.worked(p)
            for c in after:
                extra = [x for x in reach(tip) - reach(c) if kind[x] != "target"]
                self.assertEqual(extra, [], (case, c, after))
            if read < len(nodes):
                self.assertEqual(after, {tip}, case)
            else:
                line, c, last12 = [], tip, {x["commit"]["oid"] for x in nodes[-12:]}
                while kind[c] == "target" and c in last12:
                    line.append(c)
                    c = parents[c][0]
                want = set(line) | {c} if line and c in last12 else {tip}
                self.assertEqual(after, want, case)
                found += len(after) > 1
            checked += 1
        self.assertGreater(found, 300, "histories where the head is a merge of the target were tried")

    def test_a_clean_review_of_a_commit_not_among_those_read_settles_nothing_said_since(self):
        # bob asks about commit X (among the last hundred), then reports no findings in a review of
        # commit Y that is not among them: Y may be older than X (more than a hundred commits), or
        # rewritten. Only when every commit was read is Y known to be rewritten, and time decides.
        x, y = "4" * 40, "6" * 40
        window = [commit(f"{i:040x}", "2026-12-01T00:00:00Z") for i in range(1, 100)] + [commit(x, "2026-12-02T00:00:00Z")]
        finding = review("bob", "2026-12-03T00:00:00Z", "COMMENTED", x, "Please fix the lock order.")
        clean = review("bob", "2026-12-04T00:00:00Z", "COMMENTED", y, "No actionable issues.")
        for total, settled in ((150, False), (100, True)):
            t = tracker.whose_turn(pr(history={"totalCount": total, "nodes": window}, reviews={"nodes": [finding, clean]}), CFG)
            self.assertEqual(t["who"] != "author" or t["reason"] != "review by bob", settled, total)


class RelayedReviews(unittest.TestCase):
    """The author's AI reviewer and the author's agent both post from the author's account (TauCeti#52558)."""
    RELAY = ("A review of `625511e` that could not post here (403) found that the recipe configured the shared cache, while only the trusted "
             "channel guarantees a `main-YYYY-MM-DD` tag's map. A depth-1 clone also leaves `--max-revs` no ancestor to step back to.\n\n"
             "Fixed in aa88a477: the service is now `tauceti-trusted` at `trusted-cache.taucetiproject.org`, and `--max-revs` is gone.")
    REPLY = ("Reply to the GPT review of `625511e` — :robot: written by Claude for David.\n\n- [Shared cache instead of the trusted channel]"
             "(https://github.com/TauCetiProject/TauCeti/pull/52558#issuecomment-7508197730): already fixed in aa88a47")

    def said(self, *bodies):
        p = pr(author={"login": "roed-math"}, comments={"nodes": [comment("roed-math", f"2026-12-03T0{i}:00:00Z", b) for i, b in enumerate(bodies)]})
        return tracker.events(p, CFG)

    def test_a_relayed_review_that_says_where_it_was_fixed_asks_for_nothing(self):
        others, own = self.said(self.RELAY)
        self.assertEqual((others, len(own)), ([], 1))
        t = tracker.whose_turn(pr(author={"login": "roed-math"}, comments={"nodes": [comment("roed-math", "2026-12-03T00:00:00Z", self.RELAY)]}), CFG)
        self.assertEqual((t["who"], t["reason"]), ("review", "no review yet"))
        # the same finding relayed without a fix is still a review to answer
        others, own = self.said(self.RELAY.split("\n\n")[0])
        self.assertEqual(([e.get("ai") for e in others], own), ([True], []))

    def test_a_re_review_that_acknowledges_a_fix_and_raises_a_new_finding_is_a_review(self):
        body = ("Re-review of `abc1234`.\n\nFixed in abc1234: the previous path bug is resolved.\n\n"
                "### [P2] The new retry branch loses the request\n\nThe retry drops the body. Please fix this before merging.")
        others, own = self.said(body)
        self.assertEqual(([e.get("ai") for e in others], own), ([True], []))
        # from the author's other account, after someone else approved the head: still the author's to answer, not ready
        p = pr(author={"login": "roed-math"}, comments={"nodes": [comment("roed314", "2026-12-03T00:00:00Z", body)]},
               reviews={"nodes": [review("bob", "2026-12-02T12:00:00Z", "APPROVED")]})
        s = tracker.summarize("TauCetiWorker", p, CFG)
        self.assertEqual((s["turn"]["who"], s["turn"]["reason"], s["ready"]), ("author", "comment by roed314 (AI review)", False))

    def test_a_reply_written_for_the_author_is_never_a_review(self):
        for body in (self.REPLY, "Reply to CBirkbeck's review of `8d3922a` — :robot: written by Claude for David.\n\nBoth points fixed.",
                     "Reply to the re-review of `915b427` — :robot: written by Claude for David.", "🤖 Round 2, at `4d84a49`. All three taken.",
                     ":robot: Addressed at `97fae766`. 1. The race."):
            others, own = self.said(body)
            self.assertEqual((others, len(own)), ([], 1), body)

    def test_review_rounds_with_no_marker_are_reviews(self):
        for body in ("Reviewed `915b427` against `032d070`. I found two issues.", "Fourth review of `eae78a0`. I found one issue.",
                     "Re-review of `eae78a0`.\n\n## Earlier findings", "Third review of `8d3922a`. The earlier fix is incomplete.",
                     "Re-reviewed head `aa88a47`, including the README.", "## Follow-up review of `aa88a47`\n\nI checked the loop.",
                     ":robot: Review at `4db4ac0`. **1. The review CLI still trusts any posted result.**"):
            others, own = self.said(body)
            self.assertEqual(([e.get("ai") for e in others], own), ([True], []), body)


class Housekeeping(unittest.TestCase):
    """A maintainer merges the target into someone's branch and says so (TauCetiRoadmap#4619)."""
    NOTE = ("Housekeeping at `d7e435c1d44b` (drafted with Claude Code).\n\nMain is merged into this branch again. The one conflict was "
            "in the generated `umbrellas/GRH-targets.md`, which is regenerated from the merged tree with this branch's generator.")

    def test_someone_elses_housekeeping_asks_the_author_for_nothing(self):
        talk = [comment("kim", "2026-12-03T00:00:00Z"), comment("alice", "2026-12-03T05:00:00Z", "Narrowed, see the new commit."),
                comment("kim", "2026-12-04T00:00:00Z", self.NOTE)]
        t = tracker.whose_turn(pr(comments={"nodes": talk}), CFG)
        self.assertEqual((t["who"], t["on"], t["reason"]), ("reviewer", ["kim"], "answered comment"))
        # one that also asks for something is still a request
        talk[-1] = comment("kim", "2026-12-04T00:00:00Z", self.NOTE + " Please fix the stale index entry, which I left.")
        t = tracker.whose_turn(pr(comments={"nodes": talk}), CFG)
        self.assertEqual((t["who"], t["reason"]), ("author", "comment by kim"))

    def test_the_authors_own_housekeeping_is_their_word(self):
        others, own = tracker.events(pr(comments={"nodes": [comment("alice", "2026-12-04T00:00:00Z", self.NOTE)]}), CFG)
        self.assertEqual((others, len(own)), ([], 1))

    def approved_then(self, body):
        """Bob approves the head on the 3rd; Kim posts `body` on the 4th, and nobody answers."""
        s = tracker.summarize("TauCetiWorker", pr(reviews={"nodes": [review("bob", "2026-12-03T00:00:00Z", "APPROVED")]},
                                                  comments={"nodes": [comment("kim", "2026-12-04T00:00:00Z", body)]}), CFG)
        return s["turn"]["who"], s["ready"], tracker.action(s)["do"]

    def test_a_request_in_someone_elses_housekeeping_is_still_the_authors_to_answer(self):
        # Review of #62 at f2ffd00: these two do not match `findings`, and the note was left out.
        for ask in ("Could you update the stale index entry before merging?", "Please rename the stale index entry before merging.",
                    "Rename the stale index entry before merging.", "The stale index entry is for the author.",
                    "You'll need to regenerate the index.", "The stale index entry still needs a hand.", "@alice, the index entry is stale."):
            self.assertEqual(self.approved_then(self.NOTE + "\n\n" + ask), ("author", False, "answer"), ask)
        # TauCetiRoadmap#4526: a real note that leaves one point to the author
        self.assertEqual(self.approved_then(
            "Housekeeping at `70579c349c` (drafted with Claude Code), on the merge-order point quoted above.\n\n"
            "The merge order is a file of the review board, not of this pull request, so nothing needs to change here for it.\n\n"
            "The other point, an abstract lattice in a finite-dimensional space in place of `ℤ^d`, is for the author."), ("author", False, "answer"))

    def test_a_note_of_maintenance_alone_leaves_an_approval_ready_to_merge(self):
        for note in (self.NOTE,
                     # TauCetiRoadmap#1146
                     "Housekeeping at `11936ba`: merged `main` into this branch. One place needed a hand: in the RepresentationTheory index, `main` "
                     "and this branch had each rewritten the same Scope bullet on unitary representations. The bullet now has the text of `main` "
                     "with this branch's sentence kept after it. The index entry merged without a hand.",
                     self.NOTE + " The checks of the merge are at https://github.com/o/r/actions/runs/1?pr=7, and `check` is green on this head."):
            self.assertEqual(self.approved_then(note), ("review", True, "merge"), note)


class Threads(unittest.TestCase):
    def thread(self, who, at, outdated=False, resolved=False, body="Rename this."):
        c = dict(comment(who, at, body), url="t" + at)
        return {"isResolved": resolved, "isOutdated": outdated, "opening": {"nodes": [dict(comment("bob", "2026-11-20T00:00:00Z"), url="o" + at)]}, "comments": {"nodes": [c]}}

    def test_only_threads_still_waiting_for_the_author_are_unanswered(self):
        # TauCetiFleet#172 showed "open 14, current 2" with nothing left to answer; TauCetiWorker#673 "open 8, current 8".
        threads = [self.thread("alice", "2026-12-01T10:00:00Z"), self.thread("alice", "2026-12-01T10:00:01Z", outdated=True),   # the author replied
                   self.thread("bob", "2026-11-25T00:00:00Z", outdated=True),      # the lines changed since
                   self.thread("bob", "2026-11-25T00:00:01Z"),                     # pushed since, no reply
                   self.thread("bob", "2026-12-03T00:00:00Z"),                     # after the last push: unanswered
                   self.thread("bob", "2026-12-03T00:00:01Z", resolved=True)]
        s = tracker.summarize("TauCetiFleet", pr(reviewThreads={"nodes": threads}), CFG)
        self.assertEqual(s["threads"], {"open": 5, "current": 3, "unanswered": 1, "replied": 2, "pushed_since": 1, "outdated": 1})

    def test_a_review_engines_thread_from_the_authors_account_is_not_the_authors_reply(self):
        s = tracker.summarize("TauCetiFleet", pr(reviewThreads={"nodes": [self.thread("alice", "2026-12-03T00:00:00Z", body="<!--tauceti-rubric: x--> A finding.")]}), CFG)
        self.assertEqual((s["threads"]["unanswered"], s["threads"]["replied"]), (1, 0))

    def test_an_inline_finding_on_the_head_is_unanswered_when_its_review_dates_the_push(self):
        # The GPT review of c6087e3: the head committed at 19:09:49; Bob's inline finding on it written at
        # 19:15, his review submitted at 19:16:08; the first check suite created at 20:01. No push or reply
        # since: the push is dated by Bob's review, after his comment, yet the comment is about the head.
        commits = {"nodes": [{"commit": {"committedDate": "2026-12-07T19:09:49Z", "checkSuites": {"nodes": [{"createdAt": "2026-12-07T20:01:00Z"}]},
                                         "statusCheckRollup": {"contexts": {"nodes": [run("test", "SUCCESS")]}}}}]}
        inline = dict(comment("bob", "2026-12-07T19:15:00Z", "[P2] This retry loses the request."), url="t1", pullRequestReview={"commit": {"oid": HEAD}})
        thread = {"isResolved": False, "isOutdated": False, "opening": {"nodes": [inline]}, "comments": {"nodes": [inline]}}
        bob = dict(review("bob", "2026-12-07T19:16:08Z", "COMMENTED", HEAD), url="r1", comments={"nodes": [{"body": inline["body"]}]})
        s = tracker.summarize("TauCetiWorker", pr(commits=commits, reviews={"nodes": [bob]}, reviewThreads={"nodes": [thread]}), CFG)
        s["action"] = tracker.action(s)
        self.assertEqual((s["turn"]["who"], s["action"]["do"], s["threads"]["unanswered"], s["threads"]["pushed_since"]), ("author", "answer", 1, 0))

    def test_a_thread_waits_for_the_author_exactly_when_the_turn_says_it_does(self):
        # One reviewer's thread, nothing else said: at times around the author's latest work, about the
        # head, another commit of that work, an older commit, or no known commit. Two kinds of work: one
        # commit whose push is dated by its checks or by a review of it, and work followed by merges of the target.
        def single(suite):
            commit = {"committedDate": "2026-12-07T19:09:49Z", "statusCheckRollup": {"contexts": {"nodes": [run("test", "SUCCESS")]}}}
            if suite:
                commit["checkSuites"] = {"nodes": [{"createdAt": suite}]}
            return {"commits": {"nodes": [{"commit": commit}]}, "reviews": {"nodes": [review("carol", "2026-12-07T19:16:08Z", "COMMENTED", HEAD, "No actionable issues.")]}}
        merged = MergesOfTheTarget().merged_in()
        works = [single(None), single("2026-12-07T20:01:00Z"), single("2026-12-07T19:10:30Z"),
                 {k: merged[k] for k in ("history", "tail", "commits")}]
        seen = set()
        for work in works:
            when, since_work = tracker.worked(pr(**work))
            for at in ("2026-12-07T18:00:00Z", "2026-12-07T19:10:00Z", "2026-12-07T19:15:00Z", "2026-12-07T19:16:08Z", "2026-12-07T19:16:09Z", "2026-12-07T21:00:00Z", "2026-12-08T15:00:00Z"):
                for about in (HEAD, "c" * 40, "a" * 40, "9" * 40, None):
                    c = dict(comment("bob", at, "Rename this."), url="t" + at, **({"pullRequestReview": {"commit": {"oid": about}}} if about else {}))
                    thread = {"isResolved": False, "isOutdated": False, "opening": {"nodes": [c]}, "comments": {"nodes": [c]}}
                    s = tracker.summarize("TauCetiWorker", pr(reviewThreads={"nodes": [thread]}, **work), CFG)
                    waits = s["turn"]["who"] == "author" and s["turn"]["reason"] == "review thread by bob"
                    case = (when, at, about)
                    self.assertEqual((s["threads"]["unanswered"], s["threads"]["pushed_since"]), (1, 0) if waits else (0, 1), case)
                    seen.add(waits)
        self.assertEqual(seen, {True, False})


class Stacks(unittest.TestCase):
    def row(self, number, commits, **over):
        history = {"nodes": [commit(c * 40, "2026-12-01T00:00:00Z") for c in commits]}
        return tracker.summarize("TauCetiFleet", pr(number=number, headRefOid=commits[-1] * 40, history=history, **over), CFG)

    def test_a_pull_request_that_contains_anothers_head_is_stacked_on_it(self):
        # TauCetiFleet: #164 and #172 -> #309 -> #174, by ancestry, every one with base main and nothing said in #174's description.
        rows = [self.row(164, "a"), self.row(172, "b"), self.row(309, "abc"), self.row(174, "abcd")]
        memory = {}
        tracker.stacks(rows, memory)
        by = {r["number"]: r for r in rows}
        self.assertEqual(by[309]["stacked_on"], ["TauCetiFleet#164", "TauCetiFleet#172"])
        self.assertEqual(by[174]["stacked_on"], ["TauCetiFleet#309"], "only the nearest parent is named")
        self.assertEqual((by[164]["dependents"], by[309]["dependents"], by[174]["dependents"]), (["TauCetiFleet#309"], ["TauCetiFleet#174"], []))
        self.assertEqual([r["behind"] for r in rows], [[], [], [], []])

    def test_a_dependent_whose_parent_moved_on_is_behind_it(self):
        # #171 -> #174: a push to #171 that #174 has not merged in.
        memory = {}
        tracker.stacks([self.row(171, "ab"), self.row(174, "abd")], memory)
        rows = [self.row(171, "abc"), self.row(174, "abd")]
        tracker.stacks(rows, memory)
        self.assertEqual((rows[1]["stacked_on"], rows[1]["behind"], rows[0]["dependents"]), (["TauCetiFleet#171"], ["TauCetiFleet#171"], ["TauCetiFleet#174"]))
        # merged in: no longer behind
        rows = [self.row(171, "abc"), self.row(174, "abdce")]
        tracker.stacks(rows, memory)
        self.assertEqual((rows[1]["stacked_on"], rows[1]["behind"]), (["TauCetiFleet#171"], []))
        # without having seen them stacked, two pull requests that share a commit are not said to be
        rows = [self.row(171, "abc"), self.row(174, "abd")]
        tracker.stacks(rows, {})
        self.assertEqual((rows[1]["stacked_on"], rows[1]["behind"]), ([], []))

    def test_a_parents_parent_is_not_named_while_behind_the_parent(self):
        memory = {}
        tracker.stacks([self.row(1, "a"), self.row(2, "ab"), self.row(3, "abc")], memory)
        rows = [self.row(1, "a"), self.row(2, "abd"), self.row(3, "abc")]
        tracker.stacks(rows, memory)
        self.assertEqual((rows[2]["stacked_on"], rows[2]["behind"], rows[0]["dependents"]), (["TauCetiFleet#2"], ["TauCetiFleet#2"], ["TauCetiFleet#2"]))

    def test_a_description_that_names_its_own_dependent_declares_no_stack(self):
        rows = [self.row(1, "a", body="TauCetiFleet#2 builds on this; depends on #2 for its tests."), self.row(2, "ab")]
        tracker.stacks(rows, {})
        self.assertEqual((rows[0]["stacked_on"], rows[0]["behind"], rows[1]["stacked_on"]), ([], [], ["TauCetiFleet#1"]))

    def test_a_description_that_declares_the_stack_is_enough_to_know_it_is_behind(self):
        rows = [self.row(171, "abc"), self.row(174, "abd", body="Stacked on #171.")]
        tracker.stacks(rows, {})
        self.assertEqual(rows[1]["behind"], ["TauCetiFleet#171"])
        # a parent the dependent targets directly shares no commit with it, and nothing is claimed
        rows = [self.row(171, "ab"), self.row(174, "d", body="Stacked on #171.")]
        tracker.stacks(rows, {})
        self.assertEqual((rows[1]["stacked_on"], rows[1]["behind"]), (["TauCetiFleet#171"], []))

    def test_what_a_description_declares_is_kept_apart_whatever_its_state(self):
        # #174 says it is stacked on #171 and on TauCetiTools#5, neither of them open in this read.
        rows = [self.row(174, "abd", body="Stacked on #171 and TauCetiTools#5.")]
        tracker.stacks(rows, {})
        self.assertEqual((rows[0]["stacked_on"], rows[0]["_stacking"]), ([], ["TauCetiFleet#171", "TauCetiTools#5"]))
        # its own dependent, open, is still not declared by it
        rows = [self.row(1, "a", body="TauCetiFleet#2 builds on this; depends on #2 for its tests."), self.row(2, "ab")]
        tracker.stacks(rows, {})
        self.assertEqual((rows[0]["_stacking"], rows[1]["_stacking"]), ([], ["TauCetiFleet#1"]))

    def test_a_force_push_after_a_review_is_recorded(self):
        forced = {"nodes": [{"createdAt": "2026-12-03T18:33:09Z", "actor": {"login": "kim-em"}}]}   # TauCeti#45521
        s = tracker.summarize("TauCeti", pr(forced=forced, reviews={"nodes": [review("bob", "2026-12-02T12:00:00Z", "COMMENTED", "a" * 40, "One finding.")]}), CFG)
        self.assertEqual(s["force_pushed"], {"at": "2026-12-03T18:33:09Z", "by": "kim-em", "after_review": True})
        both = {"nodes": [review("bob", "2026-12-02T12:00:00Z", "COMMENTED", "a" * 40, "One finding."), review("carol", "2026-12-04T12:00:00Z", "COMMENTED", HEAD, "Another.")]}
        self.assertTrue(tracker.summarize("TauCeti", pr(forced=forced, reviews=both), CFG)["force_pushed"]["after_review"], "the earlier review saw commits that may be gone")
        self.assertNotIn("force_pushed", tracker.summarize("TauCeti", pr(), CFG))


class Incremental(GitHubStandIn, unittest.TestCase):
    """A run that reads again only what a listing says has changed."""

    def listed(self, number, files=(), **over):
        n = self.node(number, files, **over)
        n["tip"] = n["commits"]
        return n

    def test_an_unchanged_pull_request_is_not_read_again(self):
        cache, asked = {}, []
        a, b = self.listed(3), self.listed(4)
        first = self.run_build({"Plain": [a, b]}, cache, self.CFG_ONE, asked=asked, incremental=True)
        self.assertEqual((sorted(asked), first["read"]), ([3, 4], 2), "with no cache the first run reads everything")
        del asked[:]
        b = self.listed(4, updatedAt="2026-12-05T00:00:00Z", comments={"nodes": [comment("bob", "2026-12-05T00:00:00Z")]})
        second = self.run_build({"Plain": [a, b]}, cache, self.CFG_ONE, asked=asked, incremental=True)
        self.assertEqual((asked, second["read"]), ([4], 1))
        rows = {p["number"]: p["turn"]["reason"] for p in second["prs"]}
        self.assertEqual(rows, {3: "no review yet", 4: "comment by bob"})
        self.assertNotIn("_commits", second["prs"][0])
        self.assertIn("_commits", cache["prs"][0])

    def test_a_finished_check_a_conflict_and_a_running_check_are_read_again(self):
        cache, asked = {}, []
        running = dict(checks(("test", None))); running["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"][0]["status"] = "IN_PROGRESS"
        self.run_build({"Plain": [self.listed(3), self.listed(4), self.listed(5, commits=running)]}, cache, self.CFG_ONE, incremental=True)
        failed = checks(("test", "FAILURE")); failed["nodes"][0]["commit"]["statusCheckRollup"]["state"] = "FAILURE"
        nodes = [self.listed(3, commits=failed), self.listed(4, mergeable="CONFLICTING"), self.listed(5, commits=running)]
        out = self.run_build({"Plain": nodes}, cache, self.CFG_ONE, asked=asked, incremental=True)
        self.assertEqual(sorted(asked), [3, 4, 5])
        self.assertEqual({p["number"]: p["turn"]["reason"] for p in out["prs"]}, {3: "failing check: test", 4: "merge conflict", 5: "no review yet"})
        # GitHub working out mergeability again is not news
        del asked[:]
        nodes[1] = self.listed(4, mergeable="UNKNOWN")
        out = self.run_build({"Plain": nodes[:2]}, cache, self.CFG_ONE, asked=asked, incremental=True)
        self.assertEqual((asked, {p["number"]: p["conflict"] for p in out["prs"]}), ([5], {3: False, 4: True}))

    def test_a_row_read_while_mergeability_was_unknown_is_read_again_when_it_is_known(self):
        cache, asked = {}, []
        self.run_build({"Plain": [self.listed(3)]}, cache, self.CFG_ONE, incremental=True)
        moved = self.listed(3, updatedAt="2026-12-05T00:00:00Z", mergeable="UNKNOWN")
        moved["tip"] = moved["commits"]
        listing = dict(moved, mergeable="MERGEABLE")   # the listing a moment before the read
        real = tracker.read
        tracker.read = lambda owner, name, numbers: [moved] if numbers else []
        try:
            self.run_build({"Plain": [listing]}, cache, self.CFG_ONE, incremental=True)
        finally:
            tracker.read = real
        out = self.run_build({"Plain": [listing]}, cache, self.CFG_ONE, asked=asked, incremental=True)
        self.assertEqual((asked, out["prs"][0]["mergeable"]), ([3], "MERGEABLE"))

    def test_a_pull_request_retitled_into_a_skipped_title_leaves_a_mixed_repository(self):
        cfg = dict(self.CFG_MIXED, repos=[{"name": "Mixed", "outside": ["Lib/"], "skip_titles": ["^progress: "]}])
        cache = {}
        self.run_build({"Mixed": [self.listed(3, [".github/ci.yml"])]}, cache, cfg, incremental=True)
        out = self.run_build({"Mixed": [self.listed(3, [".github/ci.yml"], title="progress: a report", updatedAt=self.SOON)]}, cache, cfg, incremental=True)
        self.assertEqual(out["prs"], [])

    def test_a_prerequisite_is_where_github_says_it_is_whether_or_not_it_is_still_infrastructure(self):
        # The GPT review of a477018: closed with infrastructure changes, reopened with library changes
        # only, then merged, stayed `check`. Every history of three runs, read incrementally and in full:
        # each run, a chore after it is blocked while it is open, looked at once closed, due once merged.
        notes = {"chores": {"after": {"text": "After it", "after": ["Mixed#3"]}, "until": {"text": "Until it", "done_when": ["Mixed#3"]}}}
        kinds = [(state, files) for state in ("OPEN", "CLOSED", "MERGED") for files in ("infra", "lib")]
        want = {"OPEN": ("blocked", "due"), "CLOSED": ("check", "due"), "MERGED": ("due", "done")}
        histories = 0
        for repo, cfg in (("Mixed", self.CFG_MIXED), ("Plain", self.CFG_ONE)):
            ask = {k: dict(v, **{w: [f"{repo}#3"] for w in ("after", "done_when") if w in v}) for k, v in notes["chores"].items()}
            for incremental in (True, False):
                for history in itertools.product(kinds, repeat=3):
                    if any(a[0] == "MERGED" and b[0] != "MERGED" for a, b in zip(history, history[1:])):
                        continue   # a merge is final
                    cache = {}
                    for i, (state, files) in enumerate(history):
                        at = f"2999-01-0{i + 1}T00:00:00Z"
                        node = self.listed(3, [".github/ci.yml"] if files == "infra" else ["Lib/A.lean"], headRefOid=("e" if files == "infra" else "f") * 40,
                                           state=state, updatedAt=at, closedAt=None if state == "OPEN" else at, mergedAt=at if state == "MERGED" else None)
                        out = self.run_build({repo: [node]}, cache, cfg, notes={"chores": ask}, incremental=incremental)
                        got = {c["id"]: c["state"] for c in out["chores"]["declared"]}
                        self.assertEqual((got["after"], got["until"]), want[state], (repo, incremental, history[:i + 1]))
                    histories += 1
        self.assertEqual(histories, 2 * 2 * (4 * 4 * 6 + 4 * 2 * 2 + 2 * 2 * 2))

    def test_a_pull_request_that_closed_between_runs_moves_to_the_resolved(self):
        cache, asked = {}, []
        self.run_build({"Plain": [self.listed(3), self.listed(4)]}, cache, self.CFG_ONE, incremental=True)
        merged = self.listed(4, state="MERGED", mergedAt=self.SOON, closedAt=self.SOON, updatedAt=self.SOON)
        out = self.run_build({"Plain": [self.listed(3), merged]}, cache, self.CFG_ONE, asked=asked, incremental=True)
        self.assertEqual((asked, [p["number"] for p in out["prs"]], [(r["number"], r["outcome"]) for r in out["resolved"]]), ([4], [3], [(4, "merged")]))

    def test_a_change_of_configuration_or_an_old_full_run_reads_everything(self):
        cache, asked = {}, []
        self.run_build({"Plain": [self.listed(3)]}, cache, self.CFG_ONE, incremental=True)
        self.run_build({"Plain": [self.listed(3)]}, cache, dict(self.CFG_ONE, resolved_days=4), asked=asked, incremental=True)
        self.assertEqual(asked, [3])
        del asked[:]
        cache["full_at"] = "2026-01-01T00:00:00Z"
        self.run_build({"Plain": [self.listed(3)]}, cache, dict(self.CFG_ONE, resolved_days=4), asked=asked, incremental=True)
        self.assertEqual(asked, [3])
        del asked[:]
        self.run_build({"Plain": [self.listed(3)]}, cache, dict(self.CFG_ONE, resolved_days=4), asked=asked)
        self.assertEqual(asked, [3], "a run that is not incremental always does")

    def test_a_mixed_repository_reads_its_known_rows_by_number_and_finds_new_ones(self):
        cache, asked = {}, []
        infra, library = self.listed(3, [".github/ci.yml"]), self.listed(4, ["Lib/A.lean"])
        self.run_build({"Mixed": [infra, library]}, cache, self.CFG_MIXED, incremental=True)
        new = self.listed(5, ["scripts/tool.py"], updatedAt=self.SOON)
        out = self.run_build({"Mixed": [infra, library, new]}, cache, self.CFG_MIXED, asked=asked, incremental=True)
        self.assertEqual((asked, [p["number"] for p in out["prs"]]), ([5], [5, 3]))
        # the known one changes its files and is library work now
        moved = self.listed(3, ["Lib/B.lean"], headRefOid="c" * 40, updatedAt=self.SOON)
        out = self.run_build({"Mixed": [moved, library, new]}, cache, self.CFG_MIXED, incremental=True)
        self.assertEqual([p["number"] for p in out["prs"]], [5])

    def landed(self, number, files):
        return self.listed(number, files, state="MERGED", mergedAt=self.SOON, closedAt=self.SOON, updatedAt=self.SOON)

    def test_a_child_is_classified_again_when_its_parent_merges(self):
        # The parent lands with its ancestry: the child's head and updatedAt stay, its commits and files change.
        cache = {}
        parent, child = self.listed(3, [".github/ci.yml"]), self.listed(4, [".github/tool.py", "Lib/A.lean"], commit_count=2)
        self.assertEqual([p["number"] for p in self.run_build({"Mixed": [parent, child]}, cache, self.CFG_MIXED, incremental=True)["prs"]], [4, 3])
        out = self.run_build({"Mixed": [self.landed(3, [".github/ci.yml"]), self.listed(4, ["Lib/A.lean"])]}, cache, self.CFG_MIXED, incremental=True)
        self.assertEqual(([p["number"] for p in out["prs"]], [r["number"] for r in out["resolved"]]), ([], [3]), "infrastructure to library")
        # the other way (`test_a_diff_of_the_same_size_is_still_a_different_comparison`): newly infrastructure, and read
        cache, asked = {}, []
        parent, child = self.listed(3, [".github/tool.py", "Lib/A.lean"]), self.listed(4, ["Lib/A.lean"], commit_count=2)
        self.assertEqual([p["number"] for p in self.run_build({"Mixed": [parent, child]}, cache, self.CFG_MIXED, incremental=True)["prs"]], [3])
        out = self.run_build({"Mixed": [self.landed(3, [".github/tool.py", "Lib/A.lean"]), self.listed(4, [".github/tool.py"])]}, cache, self.CFG_MIXED,
                             asked=asked, incremental=True)
        self.assertEqual(([p["number"] for p in out["prs"]], sorted(asked)), ([4], [3, 4]), "library to infrastructure")

    def test_without_a_merge_only_what_was_updated_is_listed(self):
        real, every = tracker.pages, []

        def pages(query, owner, name, stop=None):
            if query == tracker.HEADS_QUERY:
                every.append(stop is None)
            return real(query, owner, name, stop)
        cache = {}
        self.run_build({"Mixed": [self.listed(3, [".github/ci.yml"]), self.listed(4, ["Lib/A.lean"])]}, cache, self.CFG_MIXED, incremental=True)
        tracker.pages = pages
        try:
            # a merge queue squashes what it lands and closes the pull request: nobody's commits land with it
            squashed = self.listed(3, [".github/ci.yml"], state="CLOSED", closedAt=self.SOON, updatedAt=self.SOON)
            self.run_build({"Mixed": [squashed, self.listed(4, ["Lib/A.lean"])]}, cache, self.CFG_MIXED, incremental=True)
            self.assertEqual(every, [False])
            self.run_build({"Mixed": [self.landed(5, ["Lib/B.lean"]), self.listed(4, ["Lib/A.lean"])]}, cache, self.CFG_MIXED, incremental=True)
            self.assertEqual(every, [False, False, True], "after a merge, every open pull request is listed")
        finally:
            tracker.pages = real

    def test_after_a_repository_fails_only_it_is_read_whole(self):
        cfg = dict(CFG, owner="o", repos=[{"name": "Plain"}, {"name": "Other"}], pins=[])
        repos = {"Plain": [self.listed(3)], "Other": [self.listed(8), self.listed(9)]}
        cache, asked = {}, []
        out = self.run_build(repos, cache, cfg, fail=["Other"], incremental=True)
        self.assertEqual((out["failed"], [p["number"] for p in out["prs"]]), (["Other"], [3]))
        out = self.run_build(repos, cache, cfg, asked=asked, incremental=True)
        self.assertEqual((sorted(asked), out["failed"], len(out["prs"])), ([8, 9], [], 3))

    def test_the_snapshot_carries_the_chores_and_keeps_the_pins_between_full_runs(self):
        real, reads = tracker.pins, []
        tracker.pins = lambda cfg, now, earlier=None: reads.append(now) or [{"id": "p", "state": "current"}]
        try:
            cache = {}
            first = self.run_build({"Plain": [self.listed(3)]}, cache, self.CFG_ONE, incremental=True)
            second = self.run_build({"Plain": [self.listed(3)]}, cache, self.CFG_ONE, incremental=True)
        finally:
            tracker.pins = real
        self.assertEqual((len(reads), first["chores"], second["chores"]), (1, {"declared": [], "pins": [{"id": "p", "state": "current"}], "unread": []}, first["chores"]))

    def test_a_rule_whose_first_read_failed_is_read_whole_when_it_succeeds(self):
        # The review's case: a cache warmed under one rule, the rule changed, the mixed repository's
        # first read under it fails while another succeeds, and the next run succeeds.
        under = lambda outside: dict(CFG, owner="o", repos=[{"name": "Mixed", "outside": outside}, {"name": "Plain"}], pins=[])
        repos, cache = {"Mixed": [self.listed(3, ["Lib/A.lean"])], "Plain": [self.listed(8)]}, {}
        self.assertEqual([p["id"] for p in self.run_build(repos, cache, under(["Lib/"]), incremental=True)["prs"]], ["Plain#8"])
        out = self.run_build(repos, cache, under(["Other/"]), fail=["Mixed"], incremental=True)
        self.assertEqual((out["failed"], out["full_at"]), (["Mixed"], cache["full_reads"]["Mixed"]["at"]), "every row is as old as Mixed's")
        out = self.run_build(repos, cache, under(["Other/"]), incremental=True)
        cold = self.run_build(repos, {}, under(["Other/"]))
        self.assertEqual(([p["id"] for p in out["prs"]], out["failed"]), ([p["id"] for p in cold["prs"]], []))
        self.assertEqual([p["id"] for p in out["prs"]], ["Mixed#3", "Plain#8"])

    def test_a_failed_read_changes_nothing_the_next_run_depends_on(self):
        """Random runs over a GitHub that changes between them (comments, pushes that change what a
        pull request touches, merges, closes, reopens, new pull requests), with the rule for what is
        infrastructure in the mixed repository changed now and then, and one request of the run, or
        the summary of one pull request, failing. A repository whose read fails keeps its rows and
        its closed ones as they were; and every run in which nothing failed publishes what a run with
        no cache makes of GitHub as it is then."""
        import random
        rng = random.Random(7)
        T = lambda m: f"2999-01-01T00:{m:02d}:00Z"
        rules = {"Lib": dict(CFG, owner="o", repos=[{"name": "Mixed", "outside": ["Lib/"]}, {"name": "Plain"}], pins=[]),
                 "Other": dict(CFG, owner="o", repos=[{"name": "Mixed", "outside": ["Other/"]}, {"name": "Plain"}], pins=[])}

        def github(step):
            """Both repositories after `step` minutes of changes."""
            nodes = {"Mixed": {3: self.listed(3, ["Lib/A.lean"]), 4: self.listed(4, ["scripts/x.py"])},
                     "Plain": {8: self.listed(8), 9: self.listed(9)}}
            done = lambda n, m, state: dict(n, state=state, closedAt=T(m), updatedAt=T(m), **({"mergedAt": T(m)} if state == "MERGED" else {}))
            for m in range(1, step + 1):
                k = (m * 7) % 6
                if k == 0:
                    nodes["Plain"][8] = self.listed(8, updatedAt=T(m), comments={"nodes": [comment("bob", T(m))]})
                elif k == 1:
                    nodes["Mixed"][4] = self.listed(4, ["Lib/B.lean"] if m % 2 else ["scripts/y.py"], headRefOid=f"{m:040x}", updatedAt=T(m))
                elif k == 2:
                    n = nodes["Plain"][9]
                    nodes["Plain"][9] = done(n, m, "MERGED") if n["state"] == "OPEN" else n
                elif k == 3:
                    nodes["Mixed"][6] = self.listed(6, [".github/ci.yml"], updatedAt=T(m), createdAt=T(m)) if 6 not in nodes["Mixed"] or nodes["Mixed"][6]["state"] != "OPEN" \
                        else done(nodes["Mixed"][6], m, "CLOSED")
                elif k == 4:
                    nodes["Mixed"][3] = self.listed(3, ["Lib/A.lean"], updatedAt=T(m), comments={"nodes": [comment("carol", T(m))]})
                else:
                    nodes["Plain"][10 + m] = self.listed(10 + m, updatedAt=T(m), createdAt=T(m))
            return {r: list(ns.values()) for r, ns in nodes.items()}

        def seen(out, repo=None):
            return (sorted((p["id"], p["updated"], p["head"], p["turn"]["reason"]) for p in out["prs"] if repo in (None, p["repo"])),
                    sorted((r["id"], r["outcome"]) for r in out["resolved"] if repo in (None, r["repo"])))
        real, broken = tracker.summarize, [0]
        compared = failed = 0
        try:
            for case in range(150):
                cache, step, rule, last = {}, 0, "Lib", {}
                for run in range(6):
                    step = min(step + rng.choice([0, 1, 1, 2]), 12)
                    if rng.random() < 0.3:
                        rule = "Other" if rule == "Lib" else "Lib"
                    repos, how = github(step), rng.choice(["none", "none", "call", "call", "summary"])
                    victim = rng.choice([n["number"] for ns in repos.values() for n in ns])

                    def summarize(repo, pr, cfg):
                        if how == "summary" and pr["number"] == victim:
                            raise RuntimeError("could not summarize")
                        return real(repo, pr, cfg)
                    tracker.summarize = summarize
                    out = self.run_build(repos, cache, rules[rule], fail_call=rng.randint(1, 14) if how == "call" else None, incremental=rng.random() < 0.8)
                    tracker.summarize = real
                    where = (case, run, step, rule, how)
                    for repo in ("Mixed", "Plain"):
                        if repo in out["failed"]:
                            failed += 1
                            self.assertEqual(seen(out, repo), last.get(repo, ([], [])), where)
                        else:
                            last[repo] = seen(out, repo)
                    if not out["failed"]:
                        compared += 1
                        self.assertEqual(seen(out), seen(self.run_build(repos, {}, rules[rule])), where)
        finally:
            tracker.summarize = real
        self.assertGreater(failed, 100)
        self.assertGreater(compared, 300)

    def test_the_snapshot_says_where_it_is_published_and_how_often(self):
        out = self.run_build({"Plain": []}, {}, self.CFG_ONE, incremental=True, live=True)
        self.assertEqual((out["source"], out["refresh_minutes"], out["live"]), ("live", CFG["live"]["refresh_minutes"], CFG["live"]["url"]))
        out = self.run_build({"Plain": []}, {}, self.CFG_ONE)
        self.assertEqual((out["source"], out["refresh_minutes"]), ("site", 180))


class Chores(unittest.TestCase):
    """Follow-ups carried in handoff notes on 2026-12-08, and the pins they were about."""
    NOTES = {"chores": {
        "progress-pins": {"text": "Move the roadmap gate's TauCetiProgress pin, then the worker's", "after": ["TauCetiProgress#77"], "owner": "roed-math"},
        "label-backfill": {"text": "Dispatch the label backfill for the 505 listed pull requests", "after": ["TauCeti#55156"]},
        "auto-bump": {"text": "Land the auto-bump workflow", "after": ["TauCetiRoadmap#3514"], "done_when": ["TauCetiRoadmap#4999"]},
        "now": {"text": "Delete the committed egg-info in TauCetiReview"}}}

    def work(self, open_ids=(), resolved=(), elsewhere=None, memo=None):
        prs = [{"id": i, "url": "u/" + i} for i in open_ids]
        asked = []

        def lookup(ids, cfg):
            asked.extend(ids)
            return {i: s for i, s in (elsewhere or {}).items() if i in ids}
        out = tracker.chores(self.NOTES, prs, list(resolved), CFG, {} if memo is None else memo, lookup)
        return {c["id"]: c for c in out}, asked

    def test_a_chore_is_blocked_until_what_it_comes_after_has_merged(self):
        merged = {"id": "TauCetiProgress#77", "outcome": "merged", "url": "u", "at": "2026-12-08T22:28:00Z"}
        by, asked = self.work(open_ids=["TauCeti#55156", "TauCetiRoadmap#3514"], resolved=[merged])
        self.assertEqual({i: c["state"] for i, c in by.items()}, {"progress-pins": "due", "label-backfill": "blocked", "auto-bump": "blocked", "now": "due"})
        self.assertEqual((by["progress-pins"]["since"], by["progress-pins"]["owner"], by["now"]["since"]), ("2026-12-08T22:28:00Z", "roed-math", None))
        self.assertEqual(asked, ["TauCetiRoadmap#4999"], "only what is neither open nor lately closed is asked after")

    def test_one_closed_without_merging_or_not_found_wants_a_look(self):
        closed = {"id": "TauCetiProgress#77", "outcome": "closed", "url": "u", "at": "2026-12-08T22:28:00Z"}
        by, _ = self.work(open_ids=["TauCetiRoadmap#3514"], resolved=[closed])
        self.assertEqual((by["progress-pins"]["state"], by["label-backfill"]["state"]), ("check", "check"))
        self.assertEqual(by["label-backfill"]["after"], [{"id": "TauCeti#55156", "state": "unknown", "url": None, "at": None}])

    def test_done_when_finishes_it_and_merged_ones_are_asked_after_once(self):
        memo = {}
        old = {"TauCetiRoadmap#3514": {"state": "merged", "at": "2026-12-01T00:00:00Z", "url": "u"}, "TauCetiRoadmap#4999": {"state": "open", "at": None, "url": "u"},
               "TauCetiProgress#77": {"state": "merged", "at": "2026-12-08T22:28:00Z", "url": "u"}, "TauCeti#55156": {"state": "merged", "at": "2026-12-09T00:00:00Z", "url": "u"}}
        by, asked = self.work(elsewhere=old, memo=memo)
        self.assertEqual((by["auto-bump"]["state"], by["auto-bump"]["since"], len(asked)), ("due", "2026-12-01T00:00:00Z", 4))
        old["TauCetiRoadmap#4999"] = {"state": "merged", "at": "2026-12-10T00:00:00Z", "url": "u"}
        by, asked = self.work(elsewhere=old, memo=memo)
        self.assertEqual((by["auto-bump"]["state"], asked), ("done", ["TauCetiRoadmap#4999"]))

    def test_one_closed_without_merging_is_asked_after_again_since_it_can_reopen(self):
        memo, seen = {}, []
        later = {"TauCetiRoadmap#3514": {"state": "merged", "at": "2026-12-01T00:00:00Z", "url": "u"}, "TauCetiRoadmap#4999": {"state": "open", "at": None, "url": "u"},
                 "TauCeti#55156": {"state": "merged", "at": "2026-12-01T00:00:00Z", "url": "u"}}
        for state, at in (("closed", "2026-12-08T00:00:00Z"), ("open", None), ("merged", "2026-12-10T00:00:00Z")):
            by, asked = self.work(elsewhere=dict(later, **{"TauCetiProgress#77": {"state": state, "at": at, "url": "u"}}), memo=memo)
            seen.append((by["progress-pins"]["state"], "TauCetiProgress#77" in asked))
        self.assertEqual(seen, [("check", True), ("blocked", True), ("due", True)])
        by, asked = self.work(elsewhere=later, memo=memo)
        self.assertEqual((by["progress-pins"]["state"], "TauCetiProgress#77" in asked), ("due", False), "a merge is final: not asked after again")
        # a closed one remembered by an earlier version of the cache is asked after again too, and
        # the cache then holds the new answer, which stands in only if GitHub cannot be asked
        memo = {"TauCetiProgress#77": {"state": "closed", "at": "2026-12-08T00:00:00Z", "url": "u"}}
        by, asked = self.work(elsewhere=dict(later, **{"TauCetiProgress#77": {"state": "open", "at": None, "url": "u"}}), memo=memo)
        self.assertEqual((by["progress-pins"]["state"], "TauCetiProgress#77" in asked, memo["TauCetiProgress#77"]["state"]), ("blocked", True, "open"))

    PIN = {"id": "progress", "name": "TauCetiProgress in the gate and the worker", "pinned": "TauCetiProgress", "due_days": 0, "places": [
        {"repo": "TauCetiRoadmap", "path": ".github/workflows/sync-main.yml", "pattern": next(p for p in CFG["pins"] if p["id"] == "progress")["places"][0]["pattern"]},
        {"repo": "TauCetiWorker", "path": "tauceti_worker/constants.py", "pattern": next(p for p in CFG["pins"] if p["id"] == "progress")["places"][-1]["pattern"]}]}
    A, B = "21674b78fff75fe4f9cf14d219ccf4b74fc6028c", "b" * 40

    def pins(self, gate, ref, worker, head, pinned_at="2026-12-07T16:39:27Z", due_days=0, now="2026-12-08T23:00:00Z"):
        files = {"TauCetiRoadmap": ("    uses: TauCetiProject/TauCetiProgress/.github/workflows/merge.yml@%s\n    with:\n      progress_ref: %s\n" % (gate, ref)) if gate else None,
                 "TauCetiWorker": 'PROGRESS_REF = os.environ.get("TAUCETI_PROGRESS_REF", "%s")\n' % worker}

        def read(query, owner=None, name=None, **_):
            if "HEAD:" in query:
                return {"repository": {"f0": {"text": files[name]} if files[name] else None}}
            if "history(" in query:
                return {"repository": {"ref": {"target": {"history": {"totalCount": 2}}}}}
            return {"repository": {"ref": {"target": {"oid": head, "committedDate": "2026-12-08T22:28:17Z"}}, "c0": {"committedDate": pinned_at}, "c1": {"committedDate": "2026-12-08T00:00:00Z"}}}
        return tracker.pins(dict(CFG, pins=[dict(self.PIN, due_days=due_days)]), now, read)[0]

    def test_a_pin_is_current_behind_due_or_in_disagreement(self):
        self.assertEqual(self.pins(self.A, self.A, self.A, self.A)["state"], "current")
        # TauCetiProgress main moved two commits past the pin on 2026-12-08: due at once, for a pin with no allowance
        p = self.pins(self.A, self.A, self.A, self.B)
        self.assertEqual((p["state"], p["commits"], p["head"], [x["values"] for x in p["places"]]), ("due", 2, self.B, [[self.A], [self.A]]))
        # the same a day into a week's allowance is only behind
        self.assertEqual(self.pins(self.A, self.A, self.A, self.B, due_days=7)["state"], "behind")
        self.assertEqual(self.pins(self.A, self.A, self.A, self.B, due_days=7, now="2026-12-20T00:00:00Z")["state"], "due")
        # the gate moved and the worker did not, or the workflow and its own input disagree
        self.assertEqual(self.pins(self.B, self.B, self.A, self.B)["state"], "differs")
        self.assertEqual(self.pins(self.B, self.A, self.B, self.B)["state"], "differs")

    def test_a_file_the_rule_no_longer_matches_is_said_not_guessed(self):
        p = self.pins(None, None, self.A, self.A)
        self.assertEqual((p["state"], [x["values"] for x in p["places"]]), ("unread", [[], [self.A]]))

    def test_the_rules_match_the_lines_as_they_stand_in_the_repositories(self):
        lines = {"worker-review": '    "tauceti-review @ git+https://github.com/TauCetiProject/TauCetiReview@692f602ea622a137a6371c6aa6e392e020343503",',
                 "worker-tools-ci": 'tools-rev = "7c2ee974b3fe357424d07f6acdc9afd9f92a4e6f"',
                 "roadmap-tauceti": '      "rev": "2fd255d997f47c0b5d834ee416c7015d55444ce5",\n      "name": "TauCeti",\n      "rev": "1b1ccf4b088b32fa3f23f2de1127433254a81e1e",\n      "name": "mathlib",',
                 "progress-tools": 'dependencies = ["tauceti-tools @ git+https://github.com/TauCetiProject/TauCetiTools@2177f5f0362dadd878c3892c8398c5efac86da16"]',
                 "ci-tools": "          repository: TauCetiProject/TauCetiTools\n          ref: a8b16c3dd0c0730a1963052cb520808e161222ef\n          path: .tauceti-tools"}
        for pin in CFG["pins"]:
            if pin["id"] in lines:
                found = re.findall(pin["places"][0]["pattern"], lines[pin["id"]])
                self.assertEqual(len(found), 1, pin["id"])
                self.assertRegex(found[0], r"^[0-9a-f]{40}$")

    def test_the_files_for_agents_carry_the_chores(self):
        import tempfile
        declared = [{"id": "progress-pins", "text": "Move the pins", "owner": "alice", "state": "due", "since": "2026-12-08T22:28:00Z",
                     "after": [{"id": "TauCetiProgress#77", "state": "merged", "url": "https://example.org/77", "at": "2026-12-08T22:28:00Z"}], "done_when": []},
                    {"id": "later", "text": "Dispatch the backfill", "owner": "alice", "state": "blocked", "since": None,
                     "after": [{"id": "TauCeti#55156", "state": "open", "url": "https://example.org/55156", "at": None}], "done_when": []}]
        s = tracker.summarize("TauCetiWorker", pr(), CFG)
        s["group"] = None
        s["action"] = tracker.action(s)
        result = {"generated_at": "2026-12-09T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [s],
                  "chores": {"declared": declared, "pins": [self.pins(self.A, self.A, self.A, self.B)]}}
        with tempfile.TemporaryDirectory() as d:
            tracker.write_queues(Path(d), result, "https://example.org/")
            mine = (Path(d) / "infra/alice.md").read_text()
            self.assertIn("## Chores of yours that are due (1)", mine)
            self.assertIn("- `due` Move the pins (for alice): after [TauCetiProgress#77](https://example.org/77) merged; due since 2026-12-08T22:28Z", mine)
            self.assertNotIn("Dispatch the backfill", mine)
            everything = (Path(d) / "infra/chores.md").read_text()
            self.assertIn("## Waiting for a pull request to merge (1)", everything)
            self.assertIn("- `due` TauCetiProgress in the gate and the worker: TauCetiProgress main is at bbbbbbbbbbbb, 2 commits later.", everything)
            self.assertEqual([c["id"] for c in json.loads((Path(d) / "infra/alice.json").read_text())["chores"]], ["progress-pins"])
            self.assertEqual(json.loads((Path(d) / "infra/chores.json").read_text())["pins"][0]["state"], "due")

    class FakeGitHub:
        """`gh api graphql` as it answers: a reference that does not exist is an error for the whole
        request (exit 1) that still carries the data of the others."""
        PRS = {"TauCetiProgress": {12: "MERGED", 13: "OPEN", 14: "CLOSED"}, "TauCetiTools": {5: "MERGED"}}

        def __init__(self, broken=()):
            self.broken, self.calls = set(broken), 0

        def __call__(self, args, capture_output=True, text=True):
            import subprocess
            self.calls += 1
            query = next(a for a in args if a.startswith("query="))
            name = next((a[5:] for a in args if a.startswith("name=")), None)
            data, errors = {}, []
            if name in self.broken or (name is None and "users" in self.broken):
                return subprocess.CompletedProcess(args, 1, json.dumps({"data": None, "errors": [{"type": "INTERNAL", "message": "Something went wrong"}]}), "gh: Something went wrong")
            if name is not None and name not in self.PRS:
                data, errors = {"repository": None}, [{"type": "NOT_FOUND", "path": ["repository"], "message": "Could not resolve to a Repository"}]
            elif name is not None:
                data = {"repository": {}}
                for alias, n in re.findall(r"(p\d+): pullRequest\(number: (\d+)\)", query):
                    state = self.PRS[name].get(int(n))
                    data["repository"][alias] = {"number": int(n), "state": state, "title": "t", "url": f"u/{n}", "mergedAt": "2026-12-08T00:00:00Z" if state == "MERGED" else None,
                                                 "closedAt": None if state == "OPEN" else "2026-12-08T00:00:00Z"} if state else None
                    if not state:
                        errors.append({"type": "NOT_FOUND", "path": ["repository", alias], "message": f"Could not resolve to a PullRequest with the number of {n}."})
            else:
                for alias, who in re.findall(r'(u\d+): user\(login: "([^"]+)"\)', query):
                    known = {"cbirkbeck": "CBirkbeck", "roed-math": "roed-math"}.get(who.lower())
                    data[alias] = {"login": known} if known else None
                    if not known:
                        errors.append({"type": "NOT_FOUND", "path": [alias], "message": f"Could not resolve to a User with the login of '{who}'."})
            body = json.dumps({"data": data, **({"errors": errors} if errors else {})})
            return subprocess.CompletedProcess(args, 1 if errors else 0, body, "gh: " + errors[0]["message"] if errors else "")

    def declared(self, notes, github, prs=()):
        real = tracker.subprocess.run
        tracker.subprocess.run = github
        try:
            return {c["id"]: c for c in tracker.chores(notes, list(prs), [], CFG, {})}
        finally:
            tracker.subprocess.run = real

    def test_a_reference_that_does_not_exist_changes_only_the_chores_that_name_it(self):
        # The GPT review of a477018: TauCetiProgress#12 merged, and a typo TauCetiProgress#999999999 beside it.
        notes = {"chores": {"after": {"text": "a", "after": ["TauCetiProgress#12"]}, "until": {"text": "b", "done_when": ["TauCetiProgress#12"]},
                            "typo": {"text": "c", "after": ["TauCetiProgress#999999999"]}}}
        github = self.FakeGitHub()
        by = self.declared(notes, github)
        self.assertEqual({i: c["state"] for i, c in by.items()}, {"after": "due", "until": "done", "typo": "check"})
        self.assertEqual(github.calls, 1, "a missing number is an answer, not a failure to retry")
        # Every set of references, each in a chore of its own: a chore's state is the one it has alone.
        refs = ["TauCetiProgress#12", "TauCetiProgress#13", "TauCetiProgress#14", "TauCetiProgress#999999999", "TauCetiTools#5", "TauCetiTools#77", "TauCetiNope#1"]
        alone = {r: self.declared({"chores": {"x": {"text": "x", "after": [r]}}}, self.FakeGitHub())["x"]["state"] for r in refs}
        self.assertEqual(alone, {"TauCetiProgress#12": "due", "TauCetiProgress#13": "blocked", "TauCetiProgress#14": "check", "TauCetiProgress#999999999": "check",
                                 "TauCetiTools#5": "due", "TauCetiTools#77": "check", "TauCetiNope#1": "check"})
        for k in range(2, len(refs) + 1):
            for chosen in itertools.combinations(refs, k):
                by = self.declared({"chores": {f"c{i}": {"text": r, "after": [r]} for i, r in enumerate(chosen)}}, self.FakeGitHub())
                self.assertEqual({c["text"]: c["state"] for c in by.values()}, {r: alone[r] for r in chosen}, chosen)
        # Any other error still fails the repository's request, and only that one.
        by = self.declared({"chores": {f"c{i}": {"text": r, "after": [r]} for i, r in enumerate(refs)}}, self.FakeGitHub(broken={"TauCetiTools"}))
        self.assertEqual({c["text"]: c["state"] for c in by.values()}, dict(alone, **{"TauCetiTools#5": "check"}))
        # and a failed request is not GitHub saying that there is no such pull request
        self.assertEqual({c["text"]: c["after"][0]["state"] for c in by.values() if c["text"].startswith("TauCetiTools") or "999" in c["text"]},
                         {"TauCetiTools#5": "unread", "TauCetiTools#77": "unread", "TauCetiProgress#999999999": "unknown"})

    def test_an_owner_is_one_account_whatever_the_case_it_is_written_in(self):
        # The GPT review of a477018: a pull request by CBirkbeck and a chore for "cbirkbeck" made two feeds.
        import tempfile
        s = tracker.summarize("TauCetiWorker", pr(author={"login": "CBirkbeck"}), CFG)
        s["group"] = None
        s["action"] = tracker.action(s)
        # alice pushed after CBirkbeck asked for changes: it waits on CBirkbeck
        awaited = tracker.summarize("TauCetiWorker", pr(number=8, reviews={"nodes": [review("CBirkbeck", "2026-12-01T12:00:00Z", "CHANGES_REQUESTED", "9" * 40, "Please fix.")]}), CFG)
        awaited["group"], awaited["action"] = None, tracker.action(awaited)
        self.assertEqual(awaited["turn"]["on"], ["CBirkbeck"])
        for rows in ([s], [awaited], []):
            for spellings in (["cbirkbeck"], ["CBIRKBECK", "CBirkbeck"], ["cbirkbeck", "CBirkbeck", "cBiRkBeCk"]):
                notes = {"chores": {f"c{i}": {"text": f"Chore {i}", "owner": w} for i, w in enumerate(spellings)}}
                declared = list(self.declared(notes, self.FakeGitHub(), rows).values())
                self.assertEqual({c["owner"] for c in declared}, {"CBirkbeck"}, (rows, spellings))
                result = {"generated_at": "2026-12-09T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": rows, "chores": {"declared": declared, "pins": []}}
                with tempfile.TemporaryDirectory() as d:
                    tracker.write_queues(Path(d), result, "https://example.org/")
                    people = json.loads((Path(d) / "infra/index.json").read_text())["people"]
                    self.assertEqual([p for p in people if p.lower() == "cbirkbeck"], ["CBirkbeck"], (rows, spellings))
                    mine = json.loads((Path(d) / "infra/CBirkbeck.json").read_text())
                    self.assertEqual(len(mine["chores"]), len(spellings))
                    self.assertEqual(len(mine["waiting_on_you"]) + len(mine["yours_waiting_on_others"]), len(rows))
                    self.assertEqual(sorted(f.name for f in (Path(d) / "infra").glob("*irk*")), ["CBirkbeck.json", "CBirkbeck.md"])
        # An owner GitHub does not know keeps the spelling declared, and still has one feed.
        notes = {"chores": {"a": {"text": "a", "owner": "Nobody-Here"}, "b": {"text": "b", "owner": "nobody-here"}}}
        declared = list(self.declared(notes, self.FakeGitHub()).values())
        result = {"generated_at": "2026-12-09T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [], "chores": {"declared": declared, "pins": []}}
        with tempfile.TemporaryDirectory() as d:
            tracker.write_queues(Path(d), result, "https://example.org/")
            people = json.loads((Path(d) / "infra/index.json").read_text())["people"]
            self.assertEqual(len(people), 1)
            self.assertEqual(len(json.loads((Path(d) / f"infra/{people[0]}.json").read_text())["chores"]), 2)

    def test_an_owner_whose_only_work_is_a_chore_has_files(self):
        import tempfile
        declared = [{"id": "progress-pins", "text": "Move the pins", "owner": "alice", "state": "due", "since": "2026-12-08T22:28:00Z",
                     "after": [{"id": "TauCetiProgress#77", "state": "merged", "url": "https://example.org/77", "at": "2026-12-08T22:28:00Z"}], "done_when": []},
                    {"id": "later", "text": "Dispatch the backfill", "owner": "bob", "state": "blocked", "since": None,
                     "after": [{"id": "TauCeti#55156", "state": "open", "url": "https://example.org/55156", "at": None}], "done_when": []}]
        result = {"generated_at": "2026-12-09T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [], "chores": {"declared": declared, "pins": []}}
        with tempfile.TemporaryDirectory() as d:
            tracker.write_queues(Path(d), result, "https://example.org/")
            mine = json.loads((Path(d) / "infra/alice.json").read_text())
            self.assertEqual((mine["waiting_on_you"], mine["yours_waiting_on_others"], [c["id"] for c in mine["chores"]]), ([], [], ["progress-pins"]))
            self.assertIn("## Chores of yours that are due (1)", (Path(d) / "infra/alice.md").read_text())
            # a chore that is not yet due is not work: bob has no file, and the index says the snapshot is complete
            self.assertEqual(json.loads((Path(d) / "infra/index.json").read_text())["people"], ["alice"])


class FailedReads(GitHubStandIn, unittest.TestCase):
    """What the chores read of GitHub (the pull requests they name, how an owner's login is spelled,
    the pins), and what a failed read does to the files.

    The rule: a request that fails is no answer. It changes nothing that an earlier answer published,
    and every file that depends on it says that it is incomplete; a Markdown file says what its JSON
    sibling says. Tested on every set of failing reads, after every set of changes between two runs."""
    A, B = "a" * 40, "b" * 40
    PIN = {"id": "tools", "name": "TauCetiTools in the worker", "pinned": "TauCetiTools", "branch": "main", "due_days": 0,
           "places": [{"repo": "TauCetiWorker", "path": "pyproject.toml", "pattern": "tools@([0-9a-f]{40})"}]}
    CFG_PIN = dict(CFG, owner="o", repos=[{"name": "Plain"}], pins=[PIN])
    NOTES = {"chores": {
        "c-owner": {"text": "After Progress#77, for an owner with no pull request", "after": ["TauCetiProgress#77"], "owner": "cbirkbeck"},
        "c-now": {"text": "Due now", "owner": "cbirkbeck"},
        "c-row": {"text": "After alice's Plain#3", "after": ["Plain#3"], "owner": "ALICE"},
        "c-none": {"text": "Nobody's", "after": ["TauCetiProgress#78"], "done_when": ["TauCetiProgress#79"]}}}
    BEFORE = {"p77": "OPEN", "p78": "OPEN", "p79": "OPEN", "plain3": "OPEN", "pin": A}
    AFTER = {"p77": "MERGED", "p78": "CLOSED", "p79": "MERGED", "plain3": "MERGED", "pin": B}
    READS = ("Plain", "states", "accounts", "pins")
    # What each output depends on: the repository's rows, the pull requests the chores name, the
    # owners' spelling, the pins.
    NEEDS = {"unreviewed": {"Plain"}, "person": {"Plain", "states", "accounts"}, "chores": set(READS)}
    # Which read each chore's state and the pin's depend on.
    STATE_NEEDS = {"c-owner": "states", "c-now": None, "c-row": "Plain", "c-none": "states", "tools": "pins"}

    def github(self, world, broken):
        def graphql(query, owner=None, name=None, after=None, missing=None, **_):
            if "user(login:" in query:
                if "accounts" in broken:
                    raise RuntimeError("no answer")
                return {a: {"login": {"cbirkbeck": "CBirkbeck", "alice": "alice"}[w.lower()]} for a, w in re.findall(r'(u\d+): user\(login: "([^"]+)"\)', query)}
            if name in ("TauCetiWorker", "TauCetiTools"):
                if "pins" in broken:
                    raise RuntimeError("no answer")
                if "HEAD:" in query:
                    return {"repository": {"f0": {"text": f"tools@{self.A}"}}}
                if "history(" in query:
                    return {"repository": {"ref": {"target": {"history": {"totalCount": 2}}}}}
                return {"repository": {"ref": {"target": {"oid": world["pin"], "committedDate": "2026-12-08T00:00:00Z"}}, "c0": {"committedDate": "2026-12-01T00:00:00Z"}}}
            if name == "TauCetiProgress":
                if "states" in broken:
                    raise RuntimeError("no answer")
                out = {}
                for n in re.findall(r"p(\d+): pullRequest\(number", query):
                    state = world[f"p{n}"]
                    out[f"p{n}"] = {"number": int(n), "state": state, "title": "t", "url": f"https://example.org/{n}",
                                    "mergedAt": self.SOON if state == "MERGED" else None, "closedAt": None if state == "OPEN" else self.SOON}
                return {"repository": out}
            if name == "Plain" and "Plain" in broken:
                raise RuntimeError("no answer")
            nodes = [self.listed(3, state=world["plain3"], updatedAt=self.SOON, **({} if world["plain3"] == "OPEN" else {"mergedAt": self.SOON, "closedAt": self.SOON}))]
            if "pullRequest(number" in query:
                return {"repository": {f"p{n['number']}": n for n in nodes if f"p{n['number']}:" in query}}
            want_open = "states: OPEN" in query
            return {"repository": {"pullRequests": {"pageInfo": {"hasNextPage": False, "endCursor": None},
                                                    "nodes": [n for n in nodes if (n["state"] == "OPEN") == want_open]}}}
        return graphql

    def refresh(self, world, broken, cache, out, incremental=False):
        real = tracker.graphql
        tracker.graphql = self.github(world, broken)
        try:
            result = tracker.build(self.CFG_PIN, self.NOTES, cache, incremental=incremental)
        finally:
            tracker.graphql = real
        tracker.write_queues(out, result, "https://example.org/")
        return result

    @classmethod
    def truth(cls, w):
        return {"c-owner": "due" if w["p77"] == "MERGED" else "blocked", "c-now": "due", "c-row": "due" if w["plain3"] == "MERGED" else "blocked",
                "c-none": "done" if w["p79"] == "MERGED" else "check" if w["p78"] == "CLOSED" else "blocked", "tools": "due" if w["pin"] == cls.B else "current"}

    @staticmethod
    def states(result):
        return dict({c["id"]: c["state"] for c in result["chores"]["declared"]}, tools=result["chores"]["pins"][0]["state"])

    def files(self, out):
        d = out / "infra"
        return {f.stem: json.loads(f.read_text()) for f in d.glob("*.json")}, {f.stem: f.read_text() for f in d.glob("*.md")}

    def listed(self, number, files=(), **over):
        n = self.node(number, files, **over)
        n["tip"] = n["commits"]
        return n

    def agree(self, out, broken, why, cold=False):
        """Every file says it is incomplete exactly when a read it depends on failed, and its Markdown
        says what its JSON says. `cold`: no earlier run, so a pull request of a repository that could
        not be read has no row and is asked after on its own, which fails too."""
        data, text = self.files(out)
        for stem, head in data.items():
            kind = stem if stem in ("unreviewed", "chores") else "person"   # index.json goes with the person files
            self.assertEqual(head["complete"], not (self.NEEDS[kind] & set(broken)), (stem, why))
            self.assertEqual([f["repo"] for f in head["failed"]], ["Plain"] if "Plain" in broken else [], (stem, why))
            if kind != "unreviewed":
                kinds = {u["kind"] for u in head["unread"]}
                want = {k for k, read in (("pull request", "states"), ("owner", "accounts"), ("pin", "pins")) if read in broken and read in self.NEEDS[kind]}
                self.assertEqual(kinds, want | ({"pull request"} if cold and "Plain" in broken else set()), (stem, why))
            if stem in text:
                self.assertEqual("**Incomplete.**" in text[stem], not head["complete"], (stem, why))
                for named in [f["repo"] for f in head["failed"]] + [u["id"] for u in head.get("unread", [])]:
                    self.assertIn(named, text[stem], (stem, why))
            else:
                self.assertEqual(stem, "index")

    def test_a_failed_read_changes_nothing_published_and_every_file_that_depends_on_it_says_so(self):
        import tempfile
        changes = list(self.BEFORE)
        cases = 0
        for incremental in (False, True):
            for k in range(len(changes) + 1):
                for changed in itertools.combinations(changes, k):
                    after = dict(self.BEFORE, **{c: self.AFTER[c] for c in changed})
                    for n in range(len(self.READS) + 1):
                        for broken in itertools.combinations(self.READS, n):
                            why = (incremental, changed, broken)
                            with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
                                out, cache = Path(d), {}
                                first = self.refresh(self.BEFORE, (), cache, out)
                                self.assertEqual(self.states(first), self.truth(self.BEFORE))
                                second = self.refresh(after, broken, cache, out, incremental=incremental)
                                # Each value is the new one if what it depends on was read, the last answer if not.
                                want = {i: self.truth(self.BEFORE if self.STATE_NEEDS[i] in broken else after)[i] for i in self.STATE_NEEDS}
                                if incremental:   # pins are read on full runs only: an incremental run keeps them as they were
                                    want["tools"] = self.truth(self.BEFORE)["tools"]
                                self.assertEqual(self.states(second), want, why)
                                self.assertEqual({c["owner"] for c in second["chores"]["declared"] if c["owner"]}, {"CBirkbeck", "alice"}, why)
                                data, _ = self.files(out)
                                self.assertEqual(set(data) - {"index", "unreviewed", "chores"}, {"CBirkbeck", "alice"}, why)
                                self.assertEqual(data["index"]["people"], ["CBirkbeck", "alice"], why)
                                for c in second["chores"]["declared"]:
                                    for a in c["after"] + c["done_when"]:
                                        stale = "states" in broken and a["id"].startswith("TauCetiProgress")
                                        self.assertEqual(a.get("last_read", "fresh"), first["generated_at"] if stale else "fresh", (why, a))
                                self.agree(out, broken if not incremental else tuple(b for b in broken if b != "pins"), why)
                                # The next run that reads everything says everything as it is.
                                third = self.refresh(after, (), cache, out)
                                self.assertEqual(self.states(third), self.truth(after), why)
                                self.agree(out, (), why)
                            cases += 1
        self.assertEqual(cases, 2 * 2 ** len(changes) * 2 ** len(self.READS))

    def test_a_read_that_has_never_succeeded_is_said_to_be_unread_never_missing(self):
        import tempfile
        for n in range(1, len(self.READS) + 1):
            for broken in itertools.combinations(self.READS, n):
                with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
                    out, cache = Path(d), {}
                    first = self.refresh(self.BEFORE, broken, cache, out)
                    for c in first["chores"]["declared"]:
                        for a in c["after"] + c["done_when"]:
                            self.assertNotEqual(a["state"], "unknown", (broken, a))   # a failed read is not "there is no such pull request"
                            if a["state"] == "unread":
                                self.assertIsNone(a["last_read"])
                                self.assertIn({"kind": "pull request", "id": a["id"], "last_read": None}, first["chores"]["unread"])
                    self.assertEqual(first["chores"]["pins"][0]["state"] == "unread", "pins" in broken, broken)
                    self.agree(out, broken, broken, cold=True)
                    second = self.refresh(self.BEFORE, (), cache, out)
                    self.assertEqual(self.states(second), self.truth(self.BEFORE), broken)
                    self.assertEqual(set(self.files(out)[0]) - {"index", "unreviewed", "chores"}, {"CBirkbeck", "alice"}, broken)
                    self.agree(out, (), broken)

    def test_a_canonical_feed_survives_a_failed_account_lookup(self):
        # The GPT review of f20e077, finding 1: the second run's account lookup fails through all
        # three tries of the real `gh` call; CBirkbeck.json stays, and the index says it is incomplete.
        import tempfile
        notes = {"chores": {"due": {"text": "Due now", "owner": "cbirkbeck"}}}
        github = Chores.FakeGitHub()
        owners, memo = {}, {}

        def once(broken):
            real = tracker.subprocess.run
            github.broken = set(broken)
            tracker.subprocess.run = github
            unread = []
            try:
                declared = tracker.chores(notes, [], [], CFG, memo, owners=owners, unread=unread, now="2026-12-09T0%d:00:00Z" % len(broken))
            finally:
                tracker.subprocess.run = real
            return {"generated_at": "2026-12-09T00:00:00Z", "refresh_hours": 3, "failed": [], "collected": {}, "prs": [],
                    "chores": {"declared": declared, "pins": [], "unread": unread}}
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            tracker.write_queues(Path(d), once(()), "https://example.org/")
            self.assertEqual(sorted(f.name for f in (Path(d) / "infra").glob("*irk*")), ["CBirkbeck.json", "CBirkbeck.md"])
            calls = github.calls
            tracker.write_queues(Path(d), once(("users",)), "https://example.org/")
            self.assertEqual(github.calls - calls, 3, "a failed request is tried three times")
            self.assertEqual(sorted(f.name for f in (Path(d) / "infra").glob("*irk*")), ["CBirkbeck.json", "CBirkbeck.md"])
            index = json.loads((Path(d) / "infra/index.json").read_text())
            self.assertEqual((index["people"], index["complete"], index["unread"]),
                             (["CBirkbeck"], False, [{"kind": "owner", "id": "CBirkbeck", "last_read": "2026-12-09T00:00:00Z"}]))
            self.assertIn("**Incomplete.** GitHub could not be asked about these this time", (Path(d) / "infra/CBirkbeck.md").read_text())
        # GitHub's answer that there is no such account is an answer: the declared spelling, and complete.
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            notes = {"chores": {"due": {"text": "Due now", "owner": "Nobody-Here"}}}
            tracker.write_queues(Path(d), once(()), "https://example.org/")
            index = json.loads((Path(d) / "infra/index.json").read_text())
            self.assertEqual((index["people"], index["complete"], index["unread"]), (["Nobody-Here"], True, []))

    def test_the_chores_markdown_warns_as_chores_json_does(self):
        # The GPT review of f20e077, finding 2: a prerequisite read open in Plain, then Plain fails.
        import tempfile
        cfg = dict(CFG, owner="o", repos=[{"name": "Plain"}, {"name": "Other"}], pins=[])
        notes = {"chores": {"after": {"text": "After Plain#3", "after": ["Plain#3"]}}}
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            cache = {}
            first = self.run_build({"Plain": [self.listed(3)], "Other": []}, cache, cfg, notes=notes, incremental=True)
            self.run_build({"Plain": [self.listed(3)], "Other": []}, cache, cfg, notes=notes, fail=["Plain"], incremental=True)
            second = self.run_build({"Plain": [self.listed(3)], "Other": []}, cache, cfg, notes=notes, fail=["Plain"], incremental=True)
            tracker.write_queues(Path(d), second, "https://example.org/")
            everything, text = json.loads((Path(d) / "infra/chores.json").read_text()), (Path(d) / "infra/chores.md").read_text()
            self.assertEqual((everything["complete"], everything["failed"]), (False, [{"repo": "Plain", "last_read": first["generated_at"]}]))
            self.assertIn(f"**Incomplete.** These repositories could not be read this time: Plain (its entries are from {first['generated_at']})", text)
            self.assertIn("## Waiting for a pull request to merge (1)", text)

    def test_chores_that_cannot_be_worked_out_are_not_no_chores(self):
        import tempfile
        out = self.run_build({"Plain": [self.listed(3)]}, {}, self.CFG_ONE, notes={"chores": {"broken": {"owner": "alice"}}})   # no `text`
        self.assertEqual((out["chores"]["declared"], out["chores"]["unread"]), (None, [{"kind": "chores", "id": None, "last_read": None}]))
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            tracker.write_queues(Path(d), out, "https://example.org/")
            data = {f.stem: json.loads(f.read_text()) for f in (Path(d) / "infra").glob("*.json")}
            self.assertEqual({k: v["complete"] for k, v in data.items()}, {"alice": False, "index": False, "chores": False, "unreviewed": True})
            self.assertIsNone(data["alice"]["chores"], "null, not an empty list")
            for name in ("alice.md", "chores.md"):
                self.assertIn("**Incomplete.** The declared chores could not be worked out this time", (Path(d) / "infra" / name).read_text())
            self.assertNotIn("## Due", (Path(d) / "infra/chores.md").read_text())

    def test_a_pin_that_cannot_be_read_keeps_what_it_said_and_one_that_is_not_there_needs_mending(self):
        earlier = [{"id": "tools", "name": "n", "pinned": "TauCetiTools", "branch": "main", "state": "behind", "due_days": 7, "places": [],
                    "head": self.B, "head_at": "2026-12-08T00:00:00Z", "pinned_at": "2026-12-01T00:00:00Z", "commits": 2, "read_at": "2026-12-02T00:00:00Z"}]
        cfg = dict(self.CFG_PIN, pins=[dict(self.PIN, due_days=7)])

        def failing(query, **_):
            raise RuntimeError("no answer")
        row = tracker.pins(cfg, "2026-12-03T00:00:00Z", failing, earlier)[0]
        self.assertEqual((row["state"], row["head"], row["last_read"]), ("behind", self.B, "2026-12-02T00:00:00Z"))
        # time alone moves it from behind to due: that needs no answer
        self.assertEqual(tracker.pins(cfg, "2026-12-20T00:00:00Z", failing, earlier)[0]["state"], "due")
        # never read: unread, and said to be so
        row = tracker.pins(cfg, "2026-12-03T00:00:00Z", failing, [])[0]
        self.assertEqual((row["state"], row["last_read"]), ("unread", None))
        # GitHub answers that the repository is not there: the rule needs mending, whatever was read before
        row = tracker.pins(cfg, "2026-12-03T00:00:00Z", lambda query, **_: {"repository": None}, earlier)[0]
        self.assertEqual((row["state"], "last_read" in row), ("unread", False))


class Resolution(unittest.TestCase):
    def test_the_merge_queue_closes_what_it_lands(self):
        r = tracker.resolution("TauCeti", pr(state="CLOSED", title="[Merged by Bors] - feat: a thing", closedAt="2026-12-04T00:00:00Z"), CFG)
        self.assertEqual((r["outcome"], r["title"], r["at"]), ("merged", "feat: a thing", "2026-12-04T00:00:00Z"))

    def test_a_closed_pull_request_carries_the_last_thing_said(self):
        r = tracker.resolution("TauCetiWorker", pr(state="CLOSED", closedAt="2026-12-04T00:00:00Z", comments={"nodes": [comment("bob", "2026-12-03T23:59:00Z", "Closing as superseded by #9.")]}), CFG)
        self.assertEqual((r["outcome"], r["last_comment"]["excerpt"]), ("closed", "Closing as superseded by #9."))


if __name__ == "__main__":
    unittest.main()
