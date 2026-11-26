"""称量料批和质量证书生效。"""


def __getattr__(name):
    if name.startswith('_') or name in {'service', 'analysis', 'contracts', 'certificates'}:
        raise AttributeError(name)
    from foundrychem.material_grade.charge_accounting import compat_attribute
    return compat_attribute(name)
