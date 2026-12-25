import { Button } from '@/components/ui/button';
import { useI18n } from '../../lib/i18n.tsx';
import { Card } from '../../components/ui.tsx';
import { Link } from '../../lib/router.tsx';
import { useSession } from '../../lib/state';

export function Landing() {
  const { t } = useI18n();
  const { registrationEnabled, user } = useSession();
  return (
    <>
      <section className="landing-hero">
        <div>
          <h1>{t('navigation.heist')}</h1>
          <p>{t('welcome.heidelbergSecurityTraining')}</p>
          <div className="button-row">
            <Button nativeButton={false} render={<Link href="/explore" role="link" />}>
              {t('navigation.challenges')}
            </Button>
            {!user && registrationEnabled && (
              <Button
                variant="outline"
                nativeButton={false}
                render={<Link href="/signup" role="link" />}
              >
                {t('auth.signup.title')}
              </Button>
            )}
          </div>
        </div>
      </section>
      <div className="feature-grid">
        {(
          [
            ['welcome.steps.selectTitle', 'library.browseExercisesByCategoryAndDifficulty'],
            ['welcome.steps.connectTitle', 'welcome.steps.connectDescription'],
            ['welcome.steps.submitTitle', 'welcome.steps.submitDescription'],
          ] as const
        ).map(([title, description]) => (
          <Card key={title} className="mb-0">
            <h2>{t(title)}</h2>
            <p className="muted">{t(description)}</p>
          </Card>
        ))}
      </div>
    </>
  );
}
