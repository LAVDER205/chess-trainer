import os
import sys
import unittest
from pathlib import Path
import chess
import chess.engine
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import build_training as t

class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank=t.build_originals(small=True)

    def test_positions_and_answer_sets(self):
        self.assertEqual(len(self.bank),84)
        self.assertEqual(len({p["id"] for p in self.bank}),len(self.bank))
        for p in self.bank:
            b=chess.Board(p["fen"])
            self.assertTrue(b.is_valid(),p["id"])
            self.assertEqual(set(p["legal"]),{m.uci() for m in b.legal_moves})
            self.assertTrue(set(p["answers"]) <= set(p["legal"]))
            rechecked=t.original(b,p["theme"],p["level"])
            self.assertEqual(set(p["answers"]),set(rechecked["answers"]))
            for u, san in p["answer_san"].items():
                self.assertEqual(b.san(chess.Move.from_uci(u)),san)
            for u,c in p.get("continuations",{}).items():
                x=b.copy(); x.push_uci(u);x.push_uci(c["reply"])
                self.assertEqual(x.fen(),c["fen"])
                self.assertTrue(set(c["answers"])<=set(c["legal"]))
                self.assertEqual(set(c["legal"]),{m.uci() for m in x.legal_moves})
                if p["theme"]=="mate2":
                    for ans in c["answers"]:
                        y=x.copy();y.push_uci(ans);self.assertTrue(y.is_checkmate())

    def test_user_regression_queen_capture_beats_retreat(self):
        # Screenshot before Nf7-g5: Nb3 can capture the queen on a1.
        b=chess.Board("8/2k2N2/8/4n3/8/1N6/5K2/q7 w - - 0 1")
        self.assertTrue(b.is_valid())
        m=b.parse_san("Nxa1")
        self.assertEqual(t.gain(b,m),9)
        self.assertEqual(t.original(b,"defense",2),None)
        self.assertIn(m.uci(),t.original(b,"hanging",2)["answers"])

    def test_equivalent_score(self):
        self.assertTrue(t.equivalent(chess.engine.Cp(500),chess.engine.Cp(450)))
        self.assertFalse(t.equivalent(chess.engine.Cp(500),chess.engine.Cp(200)))
        self.assertFalse(t.equivalent(chess.engine.Mate(1),chess.engine.Cp(900)))
        self.assertTrue(t.equivalent(chess.engine.Mate(2),chess.engine.Mate(2)))

    def test_no_unverified_personal(self):
        report={"analysis":[{"url":"https://www.chess.com/game/live/1","findings":{"biggest_errors":[{"fen_before":chess.STARTING_FEN,"best":"e4","played":"a3","cp_loss":200,"ply":1}]}}]}
        self.assertEqual(t.read_personal(report)[0],[])
        self.assertEqual(t.read_personal({})[0],[])

if __name__=="__main__":unittest.main()
