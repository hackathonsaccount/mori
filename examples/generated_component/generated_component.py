def run(inputs):
    if not isinstance(inputs, dict) or 'values' not in inputs:
        raise TypeError('inputs must contain values')
    values = inputs['values']
    if not isinstance(values, list):
        raise TypeError('values must be a list of finite numbers')
    out = []
    for x in values:
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise TypeError('values must be a list of finite numbers')
        xf = float(x)
        if xf != xf or xf == float('inf') or xf == float('-inf'):
            raise ValueError('values must be finite')
        y = 2.0 * xf + 1.0
        if y < -10.0: y = -10.0
        if y > 10.0: y = 10.0
        out.append(y)
    return {'values': out}
