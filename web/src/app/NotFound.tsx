// The shell's not-found view (WEB-UI FR-UI-3): what an unknown address renders, what every 404 on an authoring route
// renders too (WEB-AUTHORING FR-AUTHORING-4), and what the lazy session pages render for a bad route id (WEB-SESSION).
import { Link } from '@tanstack/react-router';
import { useT } from '../ui/i18n';
import { SearchOffIcon } from '../ui/icons';
import { StateBlock } from '../ui/StateBlock';
import en from './messages.en';

// Pages render inside the shell's single `main#content` (FR-UI-11).
export function NotFound() {
  const t = useT('app', en);
  return (
    <div className="page">
      <StateBlock
        icon={<SearchOffIcon size={20} />}
        title={t('shell.not_found.title')}
        actions={
          <Link to="/lessons" className="state-link">
            {t('shell.not_found.back')}
          </Link>
        }
      >
        <p className="muted">{t('shell.not_found.body')}</p>
      </StateBlock>
    </div>
  );
}
