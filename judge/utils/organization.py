def organization_access(user, organization):
    """Use the same section permissions for navigation and direct requests."""
    member = user.is_authenticated and user.profile in organization

    def allowed(*permissions):
        return member or (user.is_authenticated and any(user.has_perm(perm) for perm in permissions))

    return {
        'member': member,
        'problems': allowed('judge.see_organization_problem', 'judge.edit_all_problem'),
        'contests': allowed('judge.see_private_contest', 'judge.edit_all_contest'),
        'submissions': allowed('judge.view_all_submission'),
    }
