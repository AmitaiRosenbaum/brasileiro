from django.db import migrations


NEW_COVERS = {
    'Beto Chedid': 'beto-chedid-20261130.webp',
    'Cartola': 'cartola-20261130.webp',
    'João Gilberto': 'joao-gilberto-20261130.webp',
}

PREVIOUS_COVERS = {
    'Beto Chedid': '',
    'Cartola': 'book-covers/optimized/cartola-20261127.webp',
    'João Gilberto': '',
}


def install_featured_covers(apps, schema_editor):
    Book = apps.get_model('songs', 'Book')
    for title, filename in NEW_COVERS.items():
        Book.objects.filter(title=title).update(
            cover_image=f'book-covers/optimized/{filename}',
        )


def restore_previous_covers(apps, schema_editor):
    Book = apps.get_model('songs', 'Book')
    for title, cover_image in PREVIOUS_COVERS.items():
        Book.objects.filter(title=title).update(cover_image=cover_image)


class Migration(migrations.Migration):
    dependencies = [('songs', '0012_install_optimized_book_covers')]

    operations = [
        migrations.RunPython(install_featured_covers, restore_previous_covers),
    ]
