(function () {
    'use strict';

    // Clone the untouched form so each reply can opt into formatting independently.
    var composer = document.querySelector('#new-comment .comment-submit-form');
    var template = composer && composer.cloneNode(true);
    var votes = document.querySelector('dialog.comment-votes');
    var requestTimeout = 12000;
    document.querySelectorAll('.comment-display').forEach(function (article) {
        var disclosure = article.querySelector(':scope > .comment-obscured');
        var edits = article.querySelector(':scope > header .comment-edits');
        if (edits) edits.hidden = Boolean(disclosure && !disclosure.open);
        if (disclosure) disclosure.addEventListener('toggle', function () {
            if (edits) edits.hidden = !disclosure.open;
            if (disclosure.open) prepareDiscussionContent(disclosure.querySelector('.comment-content'));
        });
        var tools = article.querySelector('.comment-tools');
        if (tools) tools.addEventListener('keydown', function (event) {
            if (event.key !== 'Escape' || !tools.open) return;
            tools.open = false;
            tools.querySelector('summary').focus();
        });
        article.querySelectorAll(':scope > .comment-operation button').forEach(function (button) {
            if (button.hasAttribute('data-vote')) button.disabled = false;
            else if (button.hasAttribute('data-reply')) button.hidden = !template;
            else if (button.hasAttribute('data-votes')) button.hidden = !votes;
            else if (button.hasAttribute('data-hide')) button.hidden = false;
        });
    });

    function nameReplyFields(root, name, id) {
        root.querySelectorAll('[id],[for],[aria-controls],[aria-labelledby]').forEach(function (element) {
            ['id', 'for', 'aria-controls', 'aria-labelledby'].forEach(function (attribute) {
                var value = element.getAttribute(attribute);
                if (value) element.setAttribute(attribute, value.replace(/body$/, name).replace(/^id_parent$/, 'parent-' + id));
            });
        });
    }

    function buildReply(container, trigger, id) {
        var name = 'reply-' + id;
        var form = template.cloneNode(true);
        form.querySelectorAll('.field-error').forEach(function (error) { error.remove(); });
        nameReplyFields(form, name, id);
        form.elements.parent.value = id;
        form.elements.body.value = '';
        form.elements.body.removeAttribute('aria-invalid');
        form.elements.body.removeAttribute('aria-describedby');
        var widget = form.querySelector('.main-martor');
        widget.dataset.fieldName = name;
        widget.classList.replace('main-martor-body', 'main-martor-' + name);
        var tools = widget.querySelector('.markdown-tools').content;
        nameReplyFields(tools, name, id);
        tools.querySelector('.martor-field').classList.replace('martor-field-body', 'martor-field-' + name);
        var heading = document.createElement('h3');
        heading.id = name + '-title';
        heading.textContent = trigger.dataset.reply;
        form.setAttribute('aria-labelledby', heading.id);
        var cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'button btn-secondary';
        cancel.textContent = trigger.dataset.cancel;
        cancel.addEventListener('click', function () {
            container.hidden = true;
            trigger.setAttribute('aria-expanded', 'false');
            trigger.focus();
        });
        form.querySelector('.comment-actions button').before(cancel);
        container.classList.add('card', 'comment-submit');
        container.append(heading, form);
        trackDraft(form);
    }

    function focusDraft(form) {
        var widget = form.querySelector('.main-martor');
        var editor = widget && window.Martor?.get(widget.dataset.fieldName)?.editor;
        if (!editor) {
            form.elements.body.focus();
            return;
        }
        if (widget.querySelector('.martor-write').hidden) widget.querySelector('[role=tab]').click();
        editor.resize();
        editor.focus();
        editor.container.scrollIntoView({block: 'nearest'});
    }

    function reply(trigger, id) {
        var container = document.getElementById(trigger.getAttribute('aria-controls'));
        container.hidden = !container.hidden;
        trigger.setAttribute('aria-expanded', String(!container.hidden));
        if (container.hidden) return;
        if (!container.children.length) buildReply(container, trigger, id);
        container.scrollIntoView({block: 'nearest'});
        focusDraft(container.querySelector('form'));
    }

    function readFragment(html, selector) {
        var fragment = document.createElement('template');
        fragment.innerHTML = html;
        var element = fragment.content.firstElementChild;
        return element?.matches(selector) && !element.nextElementSibling ? element : null;
    }

    function getRevision(article, trigger, failure) {
        var edits = trigger.closest('.comment-edits');
        if (edits.hasAttribute('aria-busy')) return;
        var revision = Number(edits.dataset.revision) + Number(trigger.dataset.offset);
        var max = Number(edits.dataset.max);
        if (revision < 0 || revision > max) return;
        edits.setAttribute('aria-busy', 'true');
        $.ajax({
            url: edits.dataset.url, data: {revision: revision}, dataType: 'text', timeout: requestTimeout
        }).done(function (html) {
            if (!article.isConnected) return;
            var content = article.querySelector('.comment-content');
            var body = readFragment(html, '.comment-body');
            if (!body) {
                failure.textContent = article.dataset.failure;
                return;
            }
            edits.dataset.revision = revision;
            var buttons = edits.querySelectorAll('button');
            var active = document.activeElement === trigger;
            buttons[0].disabled = revision === 0;
            buttons[1].disabled = revision === max;
            if (active && trigger.disabled) edits.querySelector('button:enabled').focus();
            edits.querySelector('[data-current]').textContent = revision + 1;
            content.replaceChildren(body);
            prepareDiscussionContent(content);
        }).fail(function () {
            failure.textContent = article.dataset.failure;
        }).always(function () { edits.removeAttribute('aria-busy'); });
    }

    function vote(article, trigger, failure) {
        var group = trigger.closest('.comment-vote');
        if (group.hasAttribute('aria-busy') || trigger.getAttribute('aria-disabled') === 'true') return;
        group.setAttribute('aria-busy', 'true');
        $.ajax({
            type: 'POST', url: trigger.dataset.vote, data: {id: article.dataset.comment},
            dataType: 'text', timeout: requestTimeout
        }).done(function (response, status, xhr) {
            var score = xhr.getResponseHeader('X-Comment-Score');
            if (response !== 'success' || !/^-?\d+$/.test(score)) {
                failure.textContent = group.dataset.uncertain;
                return;
            }
            group.querySelector('.comment-score').textContent = score;
            trigger.setAttribute('aria-pressed', 'true');
            group.querySelectorAll('button').forEach(function (button) { button.setAttribute('aria-disabled', 'true'); });
        }).fail(function (response) {
            failure.textContent = response.status === 400 && response.getResponseHeader('Content-Type')?.startsWith('text/plain')
                ? response.responseText : group.dataset.uncertain;
        }).always(function () { group.removeAttribute('aria-busy'); });
    }

    var voteRequest;
    var voteTrigger;
    if (votes) {
        votes.querySelector('[data-retry]').addEventListener('click', loadVotes);
        votes.addEventListener('close', function () {
            // A queued close may arrive after reopening for a different comment.
            if (votes.open) return;
            voteTrigger = null;
            if (voteRequest) voteRequest.abort();
        });
    }

    function loadVotes() {
        if (voteRequest || !voteTrigger) return;
        var data = voteTrigger.closest('[data-comment]').dataset;
        var list = votes.querySelector('.vote-list');
        var retry = votes.querySelector('[data-retry]');

        function failed() {
            list.textContent = navigator.onLine ? data.failure : data.offline;
            retry.hidden = false;
        }

        if (!navigator.onLine) return failed();
        if (document.activeElement === retry) votes.querySelector('form button').focus();
        retry.hidden = true;
        list.textContent = votes.dataset.loading;
        voteRequest = $.ajax({url: voteTrigger.dataset.votes, dataType: 'text', timeout: requestTimeout});
        voteRequest.done(function (html) {
            if (!votes.open) return;
            var table = readFragment(html, '.h-scrollable-table');
            if (!table || !table.querySelector('table')) return failed();
            list.replaceChildren(table);
            registerScrollRegions(list);
        }).fail(function (xhr, status) {
            if (status !== 'abort' && votes.open) failed();
        }).always(function () { voteRequest = null; });
    }

    function showVotes(trigger) {
        if (voteRequest) voteRequest.abort();
        voteTrigger = trigger;
        votes.showModal();
        loadVotes();
    }

    function updateCommentCount() {
        var count = document.querySelectorAll('#comments li.comment').length;
        var empty = document.querySelector('#comments .no-comments-message');
        if (empty) empty.hidden = count > 0;
        var link = document.querySelector('.post-comments[href="#comments"]');
        if (!link) return;
        link.setAttribute('aria-label', link.dataset.label + ' (' + count + ')');
        link.querySelectorAll('[data-count]').forEach(function (node) { node.textContent = count; });
    }

    function removeThread(item) {
        var move = item.contains(document.activeElement);
        var neighbour = item.nextElementSibling || item.previousElementSibling || item.parentElement.closest('li.comment');
        item.remove();
        updateCommentCount();
        if (move) {
            var target = neighbour?.querySelector('.comment-obscured:not([open]) > summary, .comment-content');
            (target || document.getElementById('comments-title')).focus();
        }
    }

    function threadReplies(item) {
        var replies = Array.from(item.querySelectorAll('.comment-submit-form'));
        // A server-side validation error re-renders the reply in the main form.
        var parent = composer?.elements.parent.value;
        if (parent && item.contains(document.getElementById('comment-' + parent))) replies.push(composer);
        return replies;
    }

    function hideComment(article, button, failure) {
        var item = article.closest('li.comment');
        if (item.closest('[data-hiding]') || item.querySelector('[data-hiding]')) return;
        var forms = threadReplies(item);
        var draft = forms.find(function (form) { return form.elements.body.value || form.hasAttribute('data-posting'); });
        if (draft) {
            var container = draft.closest('.reply-comment');
            if (container?.hidden) container.parentElement.querySelector('[data-reply]').click();
            else focusDraft(draft);
            draft.querySelector('.comment-feedback').textContent = button.dataset.draft;
            return;
        }
        if (!window.confirm(button.dataset.confirm)) return;
        item.setAttribute('data-hiding', '');
        button.setAttribute('aria-busy', 'true');
        forms.forEach(function (form) { form.inert = true; });
        $.ajax({
            type: 'POST', url: button.dataset.hide, data: {id: article.dataset.comment},
            dataType: 'text', timeout: requestTimeout
        }).done(function (response) {
            if (response !== 'ok') {
                failure.textContent = button.dataset.error;
                return;
            }
            if (forms.includes(composer)) {
                composer.elements.parent.value = '';
                var title = document.querySelector('#new-comment h3[data-new]');
                if (title) title.textContent = title.dataset.new;
                trackDraft(composer);
            }
            removeThread(item);
        }).fail(function () {
            failure.textContent = button.dataset.error;
        }).always(function () {
            forms.forEach(function (form) { form.inert = false; });
            item.removeAttribute('data-hiding');
            button.removeAttribute('aria-busy');
        });
    }

    $(document).on('click', '.comment-operation button, .comment-edits button', function () {
        var article = this.closest('[data-comment]');
        if (!article || article.closest('[data-hiding]')) return;
        var failure = article.querySelector(':scope > .field-error');
        failure.textContent = '';
        if (this.hasAttribute('data-reply')) reply(this, article.dataset.comment);
        else if (!navigator.onLine) failure.textContent = article.dataset.offline;
        else if (this.hasAttribute('data-offset')) getRevision(article, this, failure);
        else if (this.dataset.vote) vote(article, this, failure);
        else if (this.dataset.votes) showVotes(this);
        else if (this.dataset.hide) hideComment(article, this, failure);
    });

    $(document).on('input', '.comment-submit-form textarea', function () {
        this.form.querySelector('.comment-feedback').textContent = '';
    });

    $(document).on('submit', '.comment-submit-form', function (event) {
        var feedback = this.querySelector('.comment-feedback');
        feedback.textContent = navigator.onLine ? '' : this.dataset.offline;
        var body = this.elements.body.value;
        if (!navigator.onLine || (/#[ \t]*include\s*<.+>|using\s+namespace|int\s+main|print\s*\(.+\)/.test(body) &&
            !window.confirm(this.dataset.codeWarning))) event.preventDefault();
    });
}());
