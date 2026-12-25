(function($) {
    'use strict';

    $(function() {

        function expandCollapsedFieldsetForHash() {
            const hash = window.location.hash;
            if (!hash || hash === '#') {
                return;
            }

            let targetId;
            try {
                targetId = decodeURIComponent(hash.slice(1));
            } catch (err) {
                targetId = hash.slice(1);
            }

            const target = document.getElementById(targetId);
            if (!target) {
                return;
            }

            let expanded = false;

            // Django >= 5.1 renders collapsible fieldsets with native <details>.
            const details = target.closest('details');
            if (details && !details.open) {
                details.open = true;
                expanded = true;
            }

            // Django < 5.1 relies on collapse.js toggling the .collapsed class.
            const fieldset = target.closest('fieldset.collapse.collapsed');
            if (fieldset) {
                const toggle = fieldset.querySelector('.collapse-toggle');
                if (toggle) {
                    toggle.click();
                } else {
                    fieldset.classList.remove('collapsed');
                }
                expanded = true;
            }

            if (expanded && typeof target.scrollIntoView === 'function') {
                target.scrollIntoView();
            }
        }

        expandCollapsedFieldsetForHash();
        if (document.readyState === 'complete') {
            expandCollapsedFieldsetForHash();
        } else {
            $(window).on('load', expandCollapsedFieldsetForHash);
        }
        $(window).on('hashchange', expandCollapsedFieldsetForHash);

        $('#content-main').on('click', '.reset-link', function(e) {
            e.preventDefault();

            const rawFieldId = this.dataset.fieldId;
            const fieldEl = document.getElementById(rawFieldId);
            const field = fieldEl ? $(fieldEl) : $('#' + rawFieldId.replace(/ /g, "\\ "));
            const fieldType = this.dataset.fieldType;
            const defaultValue = (this.dataset.default || '').trim();

            if (fieldType === 'checkbox') {
                field.prop('checked', defaultValue === 'true').trigger('change');
            } else if (fieldType === 'multi-select') {
                let defaults = [];
                try {
                    defaults = JSON.parse(defaultValue);
                } catch (err) {
                    defaults = [];
                }
                if (!Array.isArray(defaults)) {
                    defaults = [defaults];
                }
                const stringDefaults = (defaults.flat ? defaults.flat(Infinity) : defaults).map(function(v) {
                    return String(v);
                });

                // CheckboxSelectMultiple: individual checkboxes inside a wrapper
                field.find('input[type="checkbox"]').each(function() {
                    $(this).prop('checked', stringDefaults.indexOf($(this).val()) !== -1).trigger('change');
                });

                // SelectMultiple: <select multiple> element
                field.find('option').each(function() {
                    $(this).prop('selected', stringDefaults.indexOf($(this).val()) !== -1);
                });
                field.trigger('change');
            } else if (fieldType === 'multi-widget') {
                // e.g. SplitDateTimeField: one input per part, with ids ending in _0, _1, ...
                JSON.parse(defaultValue).forEach(function(value, i) {
                    $(document.getElementById(rawFieldId + '_' + i)).val(value).trigger('change');
                });
            } else {
                field.val(defaultValue).trigger('change');
            }
        });
    });
})(django.jQuery);
