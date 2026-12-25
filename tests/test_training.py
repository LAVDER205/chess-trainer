import sys
import unittest
from pathlib import Path
import chess
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import build_training as t

class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank=t.build_originals()

    def test_all_positions_and_answer_sets(self):
        self.assertEqual(len(self.bank),648)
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

    def test_personal_legal(self):
        report={"analysis":[{"url":"https://www.chess.com/game/live/1","findings":{"biggest_errors":[{"fen_before":chess.STARTING_FEN,"best":"e4","played":"a3","cp_loss":200,"ply":1}]}}]}
        personal,counts=t.read_personal(report)
        self.assertEqual(len(personal),1)
        self.assertEqual(personal[0]["answers"],["e2e4"])
        self.assertEqual(sum(counts.values()),1)
        self.assertEqual(t.read_personal({})[0],[])

if __name__=="__main__":unittest.main()
