# Odoo Staff Bridge

Connects **Odoo Community** (the staff side: people, time clock, time off) to **Odoo Enterprise** (the business side).

In Enterprise, your staff are ordinary contacts with one extra checkbox, **Staff**. Tick it, and the person appears as an employee in Community. Change a name, email, phone or job title on either side, and the other side follows. [Logins](#giving-somebody-a-login) are the one exception. Untick it, and the employee is archived, not deleted.

Made for Odoo 20. This is the code from the video "Bypassing the Lite User in Odoo: Full Setup, Step by Step", with a few repairs since then.

> **Is your version older than 20.0.1.1.0? Please [update](#a-newer-version).** Older versions have security gaps: anybody with a login in Community could read and change the contacts in Enterprise through the bridge, and whoever may edit contacts in Enterprise could get into the logins of staff in Community. Your version stands in `addons/staff_bridge/__manifest__.py`. After the update, please also [look back](#look-back).

## Read this first

- This is a teaching example. Try it with made-up people before you put real staff data in it.
- Not approved or endorsed by Odoo, and not legal advice. Odoo's light user guide and its subscription agreement describe who counts in different ways. Check your own contract, and ask Odoo.
- Anybody who works in Enterprise still needs their own seat there. Don't share logins.
- The bridge user is a normal user, so it takes a paid seat.

## What you need

- Odoo Enterprise 20 with Studio and the external API. Odoo says the external API is only on the Custom plan. Nothing gets installed on this side, so the steps are meant for Odoo Online and Odoo.sh alike. Tested on Odoo.sh.
- A computer or server with Docker.

## 1. Start Community

```bash
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env
docker compose up -d
```

Open http://localhost:8069 and create a database. Keep the master password somewhere safe. Then activate **Employees**, **Attendances**, **Time Off** and **Staff Bridge** under Apps.

## 2. Enterprise: the Staff checkbox

Open any contact, open Studio, and drag a **CheckBox** onto the form. Type the label **Staff** right away, so the technical name becomes `x_studio_staff`. Close Studio.

If your field got another name, enter that name as "Staff field" in step 5.

## 3. Enterprise: the bridge user

Settings > Users > New.

| Field | Value |
|---|---|
| Name | Staff Bridge |
| Role | User |
| Contact | Creation |
| Sales, and everything else | No |

Save, then open the menu next to the name and choose **Change Password**.

Log in as that user in a private window: your picture > **My Preferences** > **Security** > **Create API Key**. Copy the key; Odoo shows it once. Keys expire, so put the renewal in your calendar.

## 4. Test the key

```bash
URL=https://mycompany.odoo.com
DB=mycompany
read -s KEY      # paste the key, press Enter

curl $URL/json/2/res.partner/search_read \
  -H "Authorization: bearer $KEY" \
  -H "X-Odoo-Database: $DB" \
  -H "Content-Type: application/json" \
  -d '{"domain": [["name", "=", "Lena Marsh"]], "fields": ["name", "phone", "x_studio_staff"]}'
```

## 5. Community: the connection

Settings > Staff Bridge. Enter the Enterprise address, the database name and the key, then **Save and test the connection**.

## 6. An address Enterprise can reach

For a test:

```bash
cloudflared tunnel --url http://localhost:8070
```

Port 8070 is the "door" (`door.conf`). It lets through the webhook path and answers 404 to everything else. If you already have a `~/.cloudflared/config.yml` for another tunnel, it takes over and you get 404 for everything; run this from an account or computer without one.

For real use, put the door behind your own domain with HTTPS instead.

Enter the address as **Our public address** and save. Community then shows the full **Webhook address**. Treat it like a password.

The address ends with a secret, and that also stands in the logs of Odoo and of the door, so don't pass those on as they are. Whoever has it can't read or change anything, but can keep the bridge busy. For a new one, activate the developer mode (Settings, at the bottom), open Settings > Technical > **System Parameters**, search for `staff_bridge.secret`, and delete it. Then open Settings > Staff Bridge again, and put the new address into every rule in Enterprise. Until you do, changes come with the hourly comparison.

## 7. Enterprise: the automation rule

Contacts > Studio > **Automations** > New.

| Field | Value |
|---|---|
| Trigger | On create and edit |
| When updating | Name, Email, Phone, Job Position, Staff, Active |
| Action | Send Webhook Notification |
| URL | the webhook address from step 6 |
| Fields | leave empty |

## 8. Try it

Tick **Staff** on a contact and save. The person appears under Employees in Community, with the time zone of your company, or of the administrator while the company says UTC, as a new one does (Settings > Companies).

People you ticked before the rule existed: Staff Bridge > **Compare both sides**.

## Somebody leaves

Untick **Staff** in Enterprise. The employee is archived in Community and keeps all hours. Tick it again, and the same person is back.

If you archive somebody in Community instead, they stay archived, and nothing changes in Enterprise. The queue tells you once that Staff is still ticked there. Untick it, or, if archiving was a mistake, unarchive the employee in Community. An employee you delete comes back with the next comparison as long as the box is ticked.

## When something doesn't arrive

Look at Staff Bridge > **Queue** in Community. Every change is listed with its result. Failed ones are tried again by themselves, waiting longer each time, and there is a **Try again** button.

| What you see | What to check |
|---|---|
| 401 | The API key is wrong or expired |
| 403 | The bridge user may not see or change contacts |
| Enterprise did not answer | The Enterprise address, which ends before `/odoo`, and the database name |
| has a login in Enterprise | Nothing is broken, see [Giving somebody a login](#giving-somebody-a-login) |
| archived here, but Staff is still ticked | Nothing is broken, see [Somebody leaves](#somebody-leaves) |
| Nothing in the queue at all | The webhook address in the rule, and whether the tunnel is running |

## A newer version

1. Make a backup.
2. In the folder with `docker-compose.yml`, with the name of your Community database instead of `staff`:

   ```bash
   git pull
   docker compose exec odoo sh -c 'odoo --db_host=$HOST -r $USER -w $PASSWORD -d staff -u staff_bridge --stop-after-init --http-port 8099'
   docker compose restart odoo
   ```

   That also updates every other package that builds on the Staff Bridge. If you have several databases, do it for each of them.
3. Open Staff Bridge > **Compare both sides**.

### What is new in 20.0.1.1.0

Security:

- **The key of the bridge.** Before, anybody with a login in Community, even a customer with a portal login, could read and change the contacts in Enterprise through the bridge. Now only the bridge itself can. The API key could not be read. (Also in 20.0.1.0.3.)
- **The email of a login.** The email of somebody who has a login in Community isn't taken over from Enterprise any more. The link for a new password goes to that address, so whoever may edit contacts in Enterprise could have it sent to themselves, and get into that login. More under [Giving somebody a login](#giving-somebody-a-login).
- **Which contact belongs to whom.** Only the bridge decides that. Before, somebody with the right to edit employees could enter the number of any other contact over Odoo's API, and the bridge then changed that one in Enterprise.
- **Copies.** A copy of the database that is neutralized no longer has the key. More under [A copy for testing](#a-copy-for-testing).

What works better:

- Whoever comes over gets the time zone of your company. Before, it was always UTC, and the hours of an evening could land on the next day. The update corrects that for everybody from the bridge who has no login. Hours that are recorded already stay on their day.
- If a phone number is changed on both sides, the one from Community counts, and both sides match again.
- Whoever is archived in Community stays archived. Before, they came back within the hour. See [Somebody leaves](#somebody-leaves).
- Nothing is sent any more about somebody who isn't on staff in Enterprise.
- Changes to staff who also have a login in Enterprise no longer fail again and again.
- Programs can change an employee over Odoo's API again. Before, with the bridge installed, Odoo answered `missing a required argument: 'values'`.
- A change that is made while the last one is on its way isn't left out any more.
- While Enterprise can't be reached, the queue waits instead of asking again for every single change. The hourly comparison goes on by itself afterwards, also after a week.
- A wrong address is told in plain words.

### Look back

If people you don't fully trust had a login on either side before the update, spend a few minutes on this:

- In Enterprise, search the contacts for changes made by the user Staff Bridge, and see whether they make sense.
- In Community, go through Settings > Users. Does the email of every login belong to that person? If not, correct it, and give the login a new password.

## A copy for testing

A copy of your Community database has the bridge's key in it. As soon as Odoo runs with it, it works like the original: what somebody only tries out there changes the real contacts in Enterprise, and what was waiting at the time of the backup is sent. That goes for a duplicate, and also for a backup that you restore just to look at it.

So tick **Neutralize** when you duplicate or restore in the database manager (http://localhost:8069/web/database/manager). That is Odoo's own way to make a copy harmless: a red bar at the top, no emails, no scheduled jobs. Since version 20.0.1.1.0, it takes the key and the secret of the bridge out of the copy as well.

If you made the copy in another way, do the same before anybody works in it:

```bash
docker compose exec odoo sh -c 'odoo neutralize --db_host=$HOST -r $USER -w $PASSWORD -d staff-copy'
docker compose restart odoo
```

- **To try the bridge in the copy,** connect it to a copy of Enterprise, for example a staging branch on Odoo.sh. Don't take any other test database: there, the same numbers belong to other contacts. Then open Settings > Technical > **Scheduled Actions**, search for Staff Bridge, tick both, and choose Actions > **Unarchive**.
- **With two databases on one server,** Odoo can't tell which one a webhook is for, and what changes in Enterprise waits for the hourly comparison. So delete the copy when you are done, or keep it on another computer.
- **If a backup takes the place of a lost original,** don't tick Neutralize. The next comparison brings the contacts up to date.

## Giving somebody a login

Odoo takes the email and phone of a new login over to the employee, also when they are empty. So the bridge fills in what is missing on the login first. It does that with the email only if you may manage users yourself. If the login has another email, that one counts, and Enterprise gets it with the next comparison.

From then on, change that email in Community. What somebody enters in Enterprise isn't taken over any more, and the one from Community goes back there. The link for a new password is sent to this address, so whoever may edit contacts in Enterprise could otherwise get into the login. Name, phone and job title still travel both ways.

**Somebody who also has a login in Enterprise:** what is changed there comes over as usual. The other way round, Odoo lets only administrators change the contact of somebody with a login, and the bridge user is none. So a change in Community stays in Community, and the queue says so. Make it in Enterprise instead. The email of such a contact is never changed by the bridge, whatever rights its user has.

## What this does not cover

- Backups, updates, HTTPS and monitoring of your Community server
- Payroll
- Several companies in one database, or several contacts for one person
- Moving old employee records, hours or time off balances
- Privacy rules for staff data where you live
- The API key and webhook secret are stored in the Community database. Whoever is an administrator there, or has a backup, can read them.

If both sides change the same field before the bridge has carried it over, the Community value wins.

## License

LGPL-3. See `LICENSE` and `COPYING`. No warranty.

Made by [Kavalo](https://www.kavalo.ai). If you'd rather not build it yourself, we can build this for you.
