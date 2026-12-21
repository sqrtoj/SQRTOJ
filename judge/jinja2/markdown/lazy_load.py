def lazy_load(tree):
    for image in tree.xpath('.//img[@src]'):
        if not image.get('src').startswith('data:') and '-math' not in image.get('class', ''):
            image.set('loading', 'lazy')
