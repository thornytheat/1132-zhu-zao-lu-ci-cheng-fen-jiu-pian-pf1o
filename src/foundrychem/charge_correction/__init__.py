"""称重允差与不允许部分纠偏的炉次批准。"""


def __getattr__(name):
    if name.startswith('_') or name in {'service', 'analysis', 'contracts', 'certificates'}:
        raise AttributeError(name)
    from foundrychem.material_grade.charge_accounting import compat_attribute
    return compat_attribute(name)
