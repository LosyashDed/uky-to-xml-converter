
import unittest
import io
import sys
from unittest.mock import patch
from lark import Lark
from main import grammar, ConfigTransformer

class TestConfigParser(unittest.TestCase):
    def setUp(self):
        self.parser = Lark(grammar, start='start', parser='lalr')
        self.transformer = ConfigTransformer()

    def parse_and_transform(self, text):
        tree = self.parser.parse(text)
        return self.transformer.transform(tree)

    def test_basic_values(self):
        text = """
        {
            Num = 10;
            Str = "hello";
            Signed = -5;
        }
        """
        result = self.parse_and_transform(text)
        self.assertEqual(result['Num'], 10)
        self.assertEqual(result['Str'], 'hello')
        self.assertEqual(result['Signed'], -5)

    def test_constants(self):
        text = """
        const PI = 3;
        const NAME = "app";
        {
            Version = 1;
            App_name = NAME;
            Pi_val = PI;
        }
        """
        # Сбрасываем константы перед тестом
        self.transformer = ConfigTransformer()
        result = self.parse_and_transform(text)
        self.assertEqual(result['App_name'], "app")
        self.assertEqual(result['Pi_val'], 3)

    def test_nested_dict(self):
        text = """
        {
            Server = {
                Host = "localhost";
                Port = 8080;
            };
            Db = {
                Enabled = 1;
            };
        }
        """
        result = self.parse_and_transform(text)
        self.assertEqual(result['Server']['Host'], 'localhost')
        self.assertEqual(result['Db']['Enabled'], 1)

    def test_rpn_simple(self):
        # 2 + 3 = 5
        text = """
        {
            Val = $(2 3 +);
        }
        """
        result = self.parse_and_transform(text)
        self.assertEqual(result['Val'], 5)

    def test_rpn_complex(self):
        # (10 + 20) * 2 = 60
        text = """
        {
            Val = $(10 20 + 2 *);
        }
        """
        result = self.parse_and_transform(text)
        self.assertEqual(result['Val'], 60)

    def test_rpn_with_constants(self):
        # const A = 10; Val = (A + 5) = 15
        text = """
        const A = 10;
        {
            Val = $(A 5 +);
        }
        """
        self.transformer = ConfigTransformer()
        result = self.parse_and_transform(text)
        self.assertEqual(result['Val'], 15)

    def test_rpn_functions(self):
        # abs(-10) = 10
        # 10 mod 3 = 1
        text = """
        {
            Abs_val = $(-10 abs());
            Mod_val = $(10 3 mod());
        }
        """
        result = self.parse_and_transform(text)
        self.assertEqual(result['Abs_val'], 10)
        self.assertEqual(result['Mod_val'], 1)

    def test_comments(self):
        text = """
        # Это комментарий
        const X = 1; # И тут тоже
        {
            Val = X;
        }
        """
        self.transformer = ConfigTransformer()
        result = self.parse_and_transform(text)
        self.assertEqual(result['Val'], 1)

    def test_syntax_error(self):
        text = "const X = ;" # Ошибка синтаксиса
        with self.assertRaises(Exception):
            self.parse_and_transform(text)

    def test_eval_error_division_by_zero(self):
        text = """
        {
            Val = $(10 0 /);
        }
        """
        # Lark wraps exceptions in VisitError
        try:
            self.parse_and_transform(text)
        except Exception as e:
            # Check if it's VisitError and cause is ValueError
            if hasattr(e, 'orig_exc'):
                self.assertIsInstance(e.orig_exc, ValueError)
                self.assertIn("Division by zero", str(e.orig_exc))
            else:
                 # In case it's direct ValueError (if not wrapped yet or diff version)
                 self.assertIsInstance(e, ValueError)
                 self.assertIn("Division by zero", str(e))

    def test_eval_error_stack_underflow(self):
        text = """
        {
            Val = $(10 +);
        }
        """
        try:
            self.parse_and_transform(text)
        except Exception as e:
            if hasattr(e, 'orig_exc'):
                self.assertIsInstance(e.orig_exc, ValueError)
                self.assertIn("Not enough operands", str(e.orig_exc))
            else:
                 self.assertIsInstance(e, ValueError)
                 self.assertIn("Not enough operands", str(e))

if __name__ == '__main__':
    unittest.main()
