
import sys
import argparse
import xml.etree.ElementTree as ET
from lark import Lark, Transformer, v_args, exceptions

# Описание грамматики языка УКЯ
# Используем EBNF синтаксис для Lark.
#
# Ключевые моменты:
# 1. start: Жесткий порядок - сначала объявления констант, затем один корневой словарь.
# 2. Игнорируем пробелы и комментарии (стиль Python #).
# 3. Токены для чисел, имен, строк.
# 4. Выражения (expr) в постфиксной записи $( ... ).

grammar = r"""
    start: constant_decl* dict

    constant_decl: "const" NAME "=" value ";"

    dict: "{" entry* "}"

    entry: NAME "=" value ";"

    value: NUMBER           -> number
         | STRING           -> string
         | dict             -> dictionary_ref
         | const_expr       -> rpn_value
         | NAME             -> const_ref  

    const_expr: "$(" expr_body ")"
    
    // Тело выражения состоит из значений и операторов
    expr_body: (NUMBER | NAME | PLUS | MINUS | STAR | SLASH | ABS | MOD)*

    PLUS: "+"
    MINUS: "-"
    STAR: "*"
    SLASH: "/"
    ABS: "abs()"
    MOD: "mod()"

    NAME: /[_A-Z][_a-zA-Z0-9]*/
    NUMBER: /[+-]?([1-9][0-9]*|0)/
    STRING: /"[^"]*"/

    %ignore /[ \t\r\n\f]+/
    %ignore /#.*/
"""

import builtins

class ConfigTransformer(Transformer):
    """
    Класс-трансформер для обработки дерева разбора.
    Выполняет вычисление константных выражений и подстановку значений.
    """
    def __init__(self):
        super().__init__()
        self.constants = {}

    def number(self, items):
        """Преобразует токен числа в int."""
        return int(items[0])

    def string(self, items):
        """Преобразует токен строки в str (удаляя кавычки)."""
        return items[0][1:-1]

    def dict(self, items):
        """Возвращает словарь (dict) из списка entry."""
        # Фильтруем элементы, оставляя только кортежи (результат entry)
        entries = [item for item in items if isinstance(item, tuple)]
        return builtins.dict(entries)
    
    # Алиас для использования внутри value (dictionary_ref)
    def dictionary_ref(self, items):
        # Здесь items[0] будет уже словарем, так как dict обработан методом dict
        return items[0]

    def entry(self, items):
        """Возвращает пару (ключ, значение)."""
        key = str(items[0])
        value = items[1]
        return (key, value)

    def constant_decl(self, items):
        """Обрабатывает объявление константы."""
        name = str(items[0])
        value = items[1]
        self.constants[name] = value
        # Возвращаем None, чтобы не засорять дерево, но Lark может собрать None в список.
        # В правиле start мы их игнорируем или фильтруем.
        return None

    def const_ref(self, items):
        """Обрабатывает ссылку на константу (имя без объявления)."""
        name = str(items[0])
        if name not in self.constants:
            raise ValueError(f"Undefined constant: {name}")
        return self.constants[name]

    def start(self, items):
        """
        Корневое правило.
        items содержит список результатов constant_decl (Note) и один dict.
        """
        # Последний элемент - это наш целевой словарь.
        # Все предыдущие - это None от constant_decl, они нам не нужны в выводе.
        return items[-1]

    def rpn_value(self, items):
        """
        Пробрасывает уже вычисленное значение из const_expr.
        """
        return items[0]

    def const_expr(self, items):
        """
        Обрабатывает константное выражение $( ... ).
        items[0] - это результат expr_body (список токенов).
        """
        expr_list = items[0]
        # print(f"DEBUG: const_expr items={items}, expr_list={expr_list}", file=sys.stderr)
        return self._evaluate_rpn(expr_list)
    
    def expr_body(self, items):
        """
        Просто возвращает список всех элементов внутри $( ... )
        Токены приходят как есть.
        """
        return items


    def _evaluate_rpn(self, tokens):
        """
        Вычисляет выражение в обратной польской нотации.
        """
        stack = []
        # print(f"DEBUG: evaluating {tokens}", file=sys.stderr)
        
        for token in tokens:
            if token.type == 'NUMBER':
                stack.append(int(token.value))
            elif token.type == 'NAME':
                # Это имя константы
                name = str(token.value)
                if name not in self.constants:
                    raise ValueError(f"Undefined constant in expression: {name}")
                val = self.constants[name]
                if not isinstance(val, int):
                     raise ValueError(f"Constant '{name}' must be an integer for arithmetic operations")
                stack.append(val)
            else:
                # Это оператор
                op = str(token.value) # "+" или "abs()"
                
                if op == 'abs()':
                    if len(stack) < 1:
                        raise ValueError("Not enough operands for abs()")
                    a = stack.pop()
                    stack.append(abs(a))
                elif op in ('+', '-', '*', '/', 'mod()'):
                    if len(stack) < 2:
                         # DEBUG PRINT
                         # sys.stderr.write(f"DEBUG: op={op}, stack={stack}, tokens={tokens}\n")
                        raise ValueError(f"Not enough operands for {op}")
                    b = stack.pop()
                    a = stack.pop()
                    
                    if op == '+':
                        stack.append(a + b)
                    elif op == '-':
                        stack.append(a - b)
                    elif op == '*':
                        stack.append(a * b)
                    elif op == '/':
                        if b == 0:
                            raise ValueError("Division by zero")
                        stack.append(a // b) # Целочисленное деление
                    elif op == 'mod()':
                        if b == 0:
                            raise ValueError("Modulo by zero")
                        stack.append(a % b)
                else:
                    raise ValueError(f"Unknown operator: {op}")
        
        if len(stack) != 1:
            raise ValueError(f"Invalid expression: stack has {len(stack)} elements after evaluation")
        
        return stack[0]


def dict_to_xml(data, root_name="config"):
    """
    Рекурсивно преобразует словарь в XML ElementTree.
    """
    root = ET.Element(root_name)
    
    def add_items(parent, d):
        for key, value in d.items():
            child = ET.SubElement(parent, key)
            if isinstance(value, dict):
                add_items(child, value)
            else:
                child.text = str(value)

    add_items(root, data)
    return root

def main():
    parser = argparse.ArgumentParser(description="UKY to XML Converter")
    parser.add_argument("input_file", help="Path to the input configuration file")
    args = parser.parse_args()

    try:
        with open(args.input_file, "r", encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        sys.stderr.write(f"Error: File not found: {args.input_file}\n")
        sys.exit(1)

    # Инициализация парсера
    try:
        ukya_parser = Lark(grammar, start='start', parser='lalr')
    except Exception as e:
         sys.stderr.write(f"Internal Grammar Error: {e}\n")
         sys.exit(1)

    # Парсинг и трансформация
    try:
        tree = ukya_parser.parse(text)
        transformer = ConfigTransformer()
        result_dict = transformer.transform(tree)

        # Конвертация в XML
        xml_root = dict_to_xml(result_dict)
        
        # Красивый вывод (pretty print) не обязателен, но полезен.
        # В стандартном xml.etree нет встроенного pretty print (до py3.9 indent), 
        # сделаем простую сериализацию.
        # Для практической сойдет и raw XML или минимальное форматирование.
        
        if hasattr(ET, "indent"):
            ET.indent(xml_root, space="    ")
        
        xml_str = ET.tostring(xml_root, encoding="unicode")
        print(xml_str)

    except exceptions.UnexpectedLexerError as e:
        sys.stderr.write(f"Syntax Error (Lexer): {e}\n")
        sys.exit(1)
    except exceptions.UnexpectedToken as e:
        sys.stderr.write(f"Syntax Error (Parser): Unexpected token at line {e.line}, column {e.column}\n")
        sys.exit(1)
    except ValueError as e:
        sys.stderr.write(f"Evaluation Error: {e}\n")
        sys.exit(1)
    except Exception as e:
        sys.stderr.write(f"Unexpected Error: {e}\n")
        sys.exit(1)

if __name__ == "__main__":
    main()
