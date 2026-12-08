import csv
import io


def parse_csv_ranking(raw):
    if not raw or not raw.strip():
        return [], []

    reader = csv.DictReader(io.StringIO(raw))
    fieldnames = reader.fieldnames
    if not fieldnames or not {'Username', 'User', 'Global'}.issubset(fieldnames):
        return [], []

    show_team = 'Team' in fieldnames
    problems = [fieldnames[i] for i in range(3 if show_team else 2, len(fieldnames) - 2, 2)]
    users = []

    for row in reader:
        if not row or not any(row.values()):
            continue
        try:
            username = row['Username']
            full_name = row['User']
            if username is None or full_name is None or row['Global'] is None:
                continue
            scores = [float(row[prob]) for prob in problems]
            total_score = float(row['Global'])
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        users.append({
            'username': username,
            'full_name': full_name,
            'scores': scores,
            'total_score': total_score,
        })

    users.sort(key=lambda p: p['total_score'], reverse=True)

    return users, problems
