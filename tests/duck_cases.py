"""Reference inputs for ID 222, in millimetres and degrees."""


def nominal() -> dict:
    return dict(D=200., L1=200., L2=250., L3=850., H=300., s=2., L=6.,
                basis="outer", B1=90., B2=90., B3=90.)


def records():
    """Equal end lengths and angles make the two 202s indistinguishable by size."""
    from uuid import uuid4

    from razvertka.catalog import application_catalog
    from razvertka.composite.records import Child, Link, Root
    from razvertka.elements.transition_02.geometry import solve
    from razvertka.record import Record

    layout = solve(dict(nominal(), L2=200.))
    catalog = application_catalog()
    parent = str(uuid4())
    links, children = [], {}
    for member, title in zip(layout.members, ('левое', 'среднее', 'правое')):
        role = member.role
        adapter = catalog.get(member.key)
        params = adapter.prepare(dict(member.inputs))
        record = Record(instance=str(uuid4()), element=member.key, algorithm=adapter.algorithm,
                        input=params.input, seam=params.seam, sheet=params.sheet,
                        features={name: f'{role}-{name}' for name in adapter.role_types})
        links.append(Link(role, record.instance, member.key, f'id-{role}',
                          f'Утка — {title} звено.m3d', record.revision, member.pose))
        children[role] = Child(2, parent, 'Утка.a3d', role, 1, record)
    return Root(2, 1, layout.key, parent, 1, dict(layout.inputs), tuple(links)), children
