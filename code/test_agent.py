"""Unit tests (no Ollama needed). Run:  python -m unittest -v test_agent
Slow tests that need Ollama run only when the environment variable RUN_LIVE=1 is set."""
import json, os, sqlite3, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import agent
import evaluate


def tiny_db():
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE flights(carrier TEXT, origin TEXT, cancelled INT);
        CREATE TABLE airlines(carrier TEXT, airline_name TEXT);
        INSERT INTO flights VALUES ('UA','EWR',0),('DL','JFK',1);
        INSERT INTO airlines VALUES ('UA','United Air Lines'),('DL','Delta Air Lines');
    """)
    return con


class RunSqlGuard(unittest.TestCase):
    def setUp(self):
        self.con = tiny_db()

    def ok(self, sql):
        return agent.run_sql(sql, self.con)[0]

    def test_select_allowed(self):
        self.assertTrue(self.ok("SELECT COUNT(*) FROM flights"))
        self.assertTrue(self.ok("select * from flights;"))  # a final ; is fine
        self.assertTrue(self.ok("WITH x AS (SELECT 1 a) SELECT a FROM x"))

    def test_writes_refused(self):
        for sql in ("DROP TABLE flights", "DELETE FROM flights", "INSERT INTO flights VALUES ('X','Y',0)",
                    "UPDATE flights SET cancelled=1", "CREATE TABLE t(a)", "ALTER TABLE flights ADD c INT"):
            self.assertFalse(self.ok(sql), sql)

    def test_other_statements_refused(self):
        for sql in ("PRAGMA table_info(flights)", "ATTACH DATABASE 'x.db' AS x", "VACUUM"):
            self.assertFalse(self.ok(sql), sql)

    def test_stacked_statements_refused(self):
        self.assertFalse(self.ok("SELECT 1; DROP TABLE flights"))

    def test_error_text_returned(self):
        ok, text, rows = agent.run_sql("SELECT nope FROM flights", self.con)
        self.assertFalse(ok)
        self.assertIn("no such column", text)
        self.assertIsNone(rows)

    def test_empty_result_marked(self):
        ok, text, rows = agent.run_sql("SELECT * FROM flights WHERE origin='XXX'", self.con)
        self.assertTrue(ok)
        self.assertIn("(no rows)", text)

    def test_time_limits_are_set(self):
        self.assertLessEqual(agent.SQL_TIMEOUT_S * 1, 30)
        self.assertLessEqual(agent.TIME_BUDGET_S, 120)

    def test_database_file_is_read_only(self):
        con = sqlite3.connect(agent.DB_URI, uri=True)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("CREATE TABLE should_fail(a)")


class Parser(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(agent.parse_action('{"action":"run_sql","sql":"SELECT 1"}')["sql"], "SELECT 1")

    def test_thinking_tags_removed(self):
        a = agent.parse_action('<think>hmm {not json}</think>{"action":"answer","answer":"42"}')
        self.assertEqual(a["answer"], "42")

    def test_json_inside_text(self):
        a = agent.parse_action('Sure! {"action":"answer","answer":"7"} done')
        self.assertEqual(a["answer"], "7")

    def test_plain_text_becomes_answer(self):
        self.assertEqual(agent.parse_action("just words")["action"], "answer")


class Hints(unittest.TestCase):
    def setUp(self):
        self.con = tiny_db()

    def test_alias_and_table_detection(self):
        m = agent._tables_in("SELECT 1 FROM flights f JOIN airlines AS a ON f.carrier=a.carrier WHERE f.x=1", self.con)
        self.assertEqual(m["f"], "flights")
        self.assertEqual(m["a"], "airlines")

    def test_where_is_not_an_alias(self):
        m = agent._tables_in("SELECT 1 FROM flights WHERE cancelled=1", self.con)
        self.assertEqual(set(m), {"flights"})

    def test_columns_hint_lists_real_columns(self):
        h = agent.columns_hint("SELECT f.year FROM flights", self.con)
        self.assertIn("flights(carrier, origin, cancelled)", h)

    def test_value_hint_shows_real_values(self):
        h = agent.value_hint("SELECT COUNT(*) FROM flights WHERE origin = 'jfkk'", self.con)
        self.assertIn("flights.origin has no value 'jfkk'", h)
        self.assertIn("EWR", h)

    def test_value_hint_carrier_codes(self):
        h = agent.value_hint("SELECT COUNT(*) FROM flights WHERE carrier = 'Spirit'", self.con)
        self.assertIn("DL=Delta Air Lines", h)
        self.assertIn("Never substitute", h)

    def test_value_hint_empty_when_no_text_filter(self):
        self.assertEqual(agent.value_hint("SELECT COUNT(*) FROM flights WHERE cancelled = 5", self.con), "")


class Scoring(unittest.TestCase):
    def test_exact(self):
        self.assertTrue(evaluate.same_result([(5,)], [(5,)]))

    def test_rounding_to_one_decimal(self):
        self.assertTrue(evaluate.same_result([(3.04,)], [(3.0,)]))
        self.assertFalse(evaluate.same_result([(3.3,)], [(3.0,)]))

    def test_extra_columns_allowed(self):
        self.assertTrue(evaluate.same_result([("UA", 10)], [("UA",)]))

    def test_row_count_must_match(self):
        self.assertFalse(evaluate.same_result([(1,), (2,)], [(1,)]))

    def test_case_ignored_for_text(self):
        self.assertTrue(evaluate.same_result([("Delta",)], [("delta",)]))

    def test_none_rows_fail(self):
        self.assertFalse(evaluate.same_result(None, [(1,)]))


class History(unittest.TestCase):
    def test_empty_history_adds_nothing(self):
        self.assertEqual(agent._history_text(None), "")
        self.assertEqual(agent._history_text([{"question": "q", "sql": None, "answer": ""}]), "")

    def test_only_last_turns_kept(self):
        h = [{"question": f"q{i}", "sql": f"SELECT {i}", "answer": f"a{i}"} for i in range(6)]
        t = agent._history_text(h)
        self.assertIn("q5", t)
        self.assertNotIn("q2", t)
        self.assertTrue(t.endswith("New question (it may refer to the conversation above): "))


class Logging(unittest.TestCase):
    RES = {"question": "q", "answer": "a", "sql": "SELECT 1", "finished": True, "steps": [1], "errors": 0, "seconds": 1.0}

    def run_with(self, enabled):
        old = agent.LOG_PATH, agent.LOG_ENABLED
        with tempfile.TemporaryDirectory() as d:
            agent.LOG_PATH, agent.LOG_ENABLED = os.path.join(d, "sub", "q.jsonl"), enabled
            try:
                agent.log_query("rag", False, self.RES)
                if not os.path.exists(agent.LOG_PATH):
                    return None
                with open(agent.LOG_PATH) as f:
                    return f.read()
            finally:
                agent.LOG_PATH, agent.LOG_ENABLED = old

    def test_log_line_written_and_valid_json(self):
        rec = json.loads(self.run_with(True))
        self.assertEqual(rec["question"], "q")
        self.assertEqual(rec["sql_runs"], 1)

    def test_disabled_logging_writes_nothing(self):
        self.assertIsNone(self.run_with(False))


@unittest.skipUnless(os.environ.get("RUN_LIVE") == "1", "needs Ollama: set RUN_LIVE=1")
class Live(unittest.TestCase):
    def ask(self, q, **kw):
        old = agent.LOG_ENABLED
        agent.LOG_ENABLED = False
        try:
            return agent.ask(q, "rag", **kw)
        finally:
            agent.LOG_ENABLED = old

    def test_simple_count(self):
        r = self.ask("How many flights are in the database?")
        self.assertTrue(r["finished"])
        self.assertGreater(r["rows"][0][0], 6_000_000)

    def test_unknown_airline_is_refused(self):
        r = self.ask("How many Air India flights were there?")
        self.assertRegex(r["answer"].lower(), r"not|no air india|does not|don't")

    def test_follow_up_uses_previous_answer(self):
        first = self.ask("How many flights went from LAX to SFO?")
        second = self.ask("and from LAX to SAN?", history=[first])
        self.assertIn("SAN", second["sql"])
        self.assertIn("LAX", second["sql"])


if __name__ == "__main__":
    unittest.main()
