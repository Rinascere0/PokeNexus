"""任务 0.3：PCG32 参考向量与确定性。"""

import copy
import unittest

from nexus.core.rng import Rng

# 与 PCG 官方演示输出一致（见 docs/design/04_RULES_ALGORITHMS_A.md 第 1 节）
VECTORS = {
    (42, 54): [0xA15C02B7, 0x7B47F409, 0xBA1D3330, 0x83D2F293, 0xBFA4784B, 0xCBED606E],
    (1, 54): [0x9B6BDDA9, 0x0C31FC48, 0xCE97F8EF, 0x822C03D4, 0x943E8CF2, 0x1B75DDE3],
    (123456789, 987654321): [0x70AA3B49, 0x2FE445CB, 0xC5EA87B6, 0x06DD9503, 0xF424BE99, 0x772B761B],
}


class TestPcg32(unittest.TestCase):
    def test_reference_vectors(self):
        for (seed, stream), expected in sorted(VECTORS.items()):
            rng = Rng(seed, stream)
            got = [rng.next_u32() for _ in expected]
            self.assertEqual(got, expected, "seed=%d stream=%d" % (seed, stream))

    def test_output_is_32_bit(self):
        rng = Rng(7)
        for _ in range(1000):
            self.assertTrue(0 <= rng.next_u32() <= 0xFFFFFFFF)

    def test_same_seed_same_sequence(self):
        left, right = Rng(99), Rng(99)
        self.assertEqual([left.next_u32() for _ in range(200)],
                         [right.next_u32() for _ in range(200)])

    def test_different_seed_diverges(self):
        self.assertNotEqual(Rng(1).next_u32(), Rng(2).next_u32())

    def test_bounded_in_range_and_covers_all_values(self):
        rng = Rng(5)
        seen = set()
        for _ in range(2000):
            v = rng.bounded(7)
            self.assertTrue(0 <= v < 7)
            seen.add(v)
        self.assertEqual(seen, set(range(7)))

    def test_bounded_rejects_nonpositive(self):
        with self.assertRaises(ValueError):
            Rng(1).bounded(0)

    def test_bounded_unbiased(self):
        # 3 不整除 2^32，模偏差会被拒绝采样消除：10 万次抽样中三个值的频数差异应很小
        rng = Rng(11)
        counts = [0, 0, 0]
        for _ in range(120000):
            counts[rng.bounded(3)] += 1
        for c in counts:
            self.assertLess(abs(c - 40000), 1500)

    def test_shuffle_is_permutation_and_deterministic(self):
        src = list(range(50))
        a, b = list(src), list(src)
        Rng(3).shuffle(a)
        Rng(3).shuffle(b)
        self.assertEqual(a, b)
        self.assertEqual(sorted(a), src)
        self.assertNotEqual(a, src)

    def test_shuffle_empty_and_single(self):
        rng = Rng(3)
        empty = []  # type: list
        rng.shuffle(empty)
        one = [1]
        rng.shuffle(one)
        self.assertEqual((empty, one), ([], [1]))

    def test_sample_does_not_mutate_input(self):
        src = [3, 1, 2]
        got = Rng(4).sample(src, 2)
        self.assertEqual(src, [3, 1, 2])
        self.assertEqual(len(got), 2)
        self.assertEqual(len(set(got)), 2)
        self.assertTrue(all(g in src for g in got))
        self.assertEqual(Rng(4).sample(src, 2), got)      # 同 seed 可复现

    def test_sample_bounds(self):
        with self.assertRaises(ValueError):
            Rng(1).sample([1, 2], 3)
        self.assertEqual(Rng(1).sample([1, 2], 0), [])

    def test_choice_empty_raises(self):
        with self.assertRaises(IndexError):
            Rng(1).choice([])

    def test_serialize_roundtrip_preserves_stream(self):
        rng = Rng(77)
        for _ in range(13):
            rng.next_u32()
        clone = Rng.from_dict(rng.to_dict())
        self.assertEqual(
            [rng.next_u32() for _ in range(50)],
            [clone.next_u32() for _ in range(50)])

    def test_state_always_masked_to_64_bits(self):
        rng = Rng(0xDEADBEEF)
        for _ in range(500):
            rng.next_u32()
            self.assertLessEqual(rng.state, 0xFFFFFFFFFFFFFFFF)

    def test_copy_is_independent(self):
        rng = Rng(21)
        dup = copy.deepcopy(rng)
        rng.next_u32()
        self.assertNotEqual(rng.state, dup.state)


if __name__ == "__main__":
    unittest.main()
