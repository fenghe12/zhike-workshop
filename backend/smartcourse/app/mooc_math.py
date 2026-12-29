"""Independent arithmetic and symbolic checks without evaluating generated Python."""
import ast
import math


def symbolic_expression(text, bindings=None, assumptions=None):
    import sympy as s
    bindings=bindings or {};assumptions=assumptions or {}
    functions={'sin':s.sin,'cos':s.cos,'tan':s.tan,'exp':s.exp,'log':s.log,'sqrt':s.sqrt,
               'Abs':s.Abs,'Matrix':s.Matrix,'diff':s.diff,'Sum':s.Sum,'Product':s.Product,
               'Min':s.Min,'Max':s.Max,'factorial':s.factorial}
    constants={'pi':s.pi,'E':s.E}
    def convert(node):
        if isinstance(node,ast.Constant) and isinstance(node.value,(int,float)) and not isinstance(node.value,bool):
            if not math.isfinite(node.value):raise ValueError('数学表达式包含无效常数。')
            return s.Integer(node.value) if isinstance(node.value,int) else s.Float(node.value)
        if isinstance(node,ast.Name):
            if node.id in bindings:return symbolic_expression(str(bindings[node.id]))
            if node.id in constants:return constants[node.id]
            flags=assumptions.get(node.id,{})
            if not isinstance(flags,dict) or not set(flags)<={'real','positive','negative','integer','nonzero','nonnegative'}:
                raise ValueError('数学条件格式无效。')
            return s.Symbol(node.id,**flags)
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            value=convert(node.operand);return -value if isinstance(node.op,ast.USub) else value
        if isinstance(node,ast.BinOp):
            a,b=convert(node.left),convert(node.right)
            if isinstance(node.op,ast.Add):return a+b
            if isinstance(node.op,ast.Sub):return a-b
            if isinstance(node.op,ast.Mult):return a*b
            if isinstance(node.op,ast.Div):return a/b
            if isinstance(node.op,ast.Pow):
                if b.is_number and abs(float(b))>1000:raise ValueError('数学验证指数超出可执行范围，需要专门审查。')
                return a**b
            if isinstance(node.op,ast.MatMult):return a*b
        if isinstance(node,(ast.List,ast.Tuple)):
            values=[convert(n) for n in node.elts]
            return tuple(values) if isinstance(node,ast.Tuple) else values
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in functions and not node.keywords:
            return functions[node.func.id](*(convert(a) for a in node.args))
        raise ValueError('数学验证只接受明确的算式、符号、条件与数学函数。')
    try:tree=ast.parse(text,mode='eval')
    except SyntaxError as error:raise ValueError('数学表达式语法无效：'+error.msg)from error
    if sum(1 for _ in ast.walk(tree))>1000:raise ValueError('数学表达式需要分步审查。')
    return convert(tree.body)


def inspect_math_statement(statement):
    import sympy as s
    left=symbolic_expression(statement['left'],statement.get('bindings'),statement.get('assumptions'))
    right=symbolic_expression(statement['right'],statement.get('bindings'),statement.get('assumptions'))
    difference=s.simplify(left-right)
    if isinstance(difference,s.MatrixBase):passed=all(x==0 for x in difference)
    elif difference==0:passed=True
    elif difference.is_number:
        try:passed=abs(complex(difference.evalf()))<=1e-9
        except TypeError:passed=False
    else:passed=False
    return {'id':statement.get('id'),'location':statement.get('location'),'passed':passed,
        'left':str(left),'right':str(right),'difference':str(difference),
        'method':'independent_sympy_ast_construction','conditions':statement.get('assumptions',{})}
