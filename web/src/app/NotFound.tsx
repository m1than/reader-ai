// The shell's not-found view (WEB-UI FR-UI-3): what an unknown address renders, and what every 404 on an authoring route
// renders too (WEB-AUTHORING FR-AUTHORING-4). It renders inside the shell's main#content.
import { Link } from '@tanstack/react-router';
import { useT } from '../ui/i18n';
import { SearchOffIcon } from '../ui/icons';
import { StateBlock } from '../ui/StateBlock';
import en from './messages.en';

export function NotFound() {
  const t = useT('app', en);
  return (
    <div className="page">
      <StateBlock
        icon={<SearchOffIcon size={20} />}
        title={t('shell.not_found.title')}
        actions={
          <Link to="/" className="state-link">
            {t('shell.not_found.back')}
          </Link>
        }
      >
        <p className="muted">{t('shell.not_found.body')}</p>
      </StateBlock>
    </div>
  );
}
