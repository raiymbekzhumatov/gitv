"""API error messages in the visitor's language.

Errors are raised in English; when the site is in Russian (the gitv-lang cookie the site sets, or an
Accept-Language that starts with ru) the exception handler in main.py swaps the message for its Russian
version here. A message missing from the table goes out in English.
"""

import re

from fastapi import Request

RU = {
    # Sign-in and accounts
    "Could not validate credentials": "Не удалось проверить вход. Войдите снова.",
    "This account is banned.": "Этот аккаунт заблокирован.",
    "Only an admin can do this.": "Это может сделать только админ.",
    "Only event organizers and admins can edit players.": "Редактировать игроков могут только организаторы и админы.",
    "Only event organizers and admins can fill in results.": "Заполнять результаты могут только организаторы и админы.",
    "Only a super admin can do this.": "Это может сделать только супер-админ.",
    # The year's top players (routers/top_players.py)
    "No such list.": "Такого рейтинга нет.",
    "The list has fewer places.": "В рейтинге меньше мест.",
    "This player can't be picked.": "Этого игрока выбрать нельзя.",
    "This place is already out.": "Это место уже открыто.",
    "This player is already in the top.": "Этот игрок уже есть в топе.",
    "You can see the whole list already, so you can't play.": "Вы уже видите весь рейтинг, поэтому играть нельзя.",
    "Remove the places past the list's size first.": "Сначала удалите места за пределами нового размера.",
    "The top five come out together: pick all five.": "Топ-5 публикуется только целиком: выберите все пять мест.",
    "Sign-up expired. Start again with Discord.": "Время регистрации истекло. Начните заново через Discord.",
    "This Discord account already has a GITV profile. Sign in instead.": "У этого Discord-аккаунта уже есть профиль GITV. Просто войдите.",
    "This nickname is taken.": "Этот ник занят.",
    # Results filled in by hand
    "Give each player's times once.": "Укажите время каждого игрока один раз.",
    "No such player in this game.": "В этой игре нет такого игрока.",
    "Each room's time must be between 0 and 300 seconds.": "Время комнаты должно быть от 0 до 300 секунд.",
    "Restarts must be between 0 and 99.": "Рестартов может быть от 0 до 99.",
    "No such game in this match.": "В этом матче нет такой игры.",
    "This game has no times filled in by hand.": "В этой игре нет времени, заполненного вручную.",
    "A technical defeat can only be given in a game of two players.": "Тех. поражение можно назначить только в игре двух игроков.",
    "This game has no technical defeat given by hand.": "В этой игре нет тех. поражения, назначенного вручную.",
    "This match isn't on the draft site.": "Этого матча нет на сайте драфтов.",
    "The draft site didn't answer. Try again later.": "Сайт драфтов не ответил. Попробуйте позже.",
    "You can only fill in results of your own tournaments.": "Заполнять результаты можно только в турнирах своих организаторов.",
    "You can only schedule matches of your own tournaments.": "Расписывать можно только матчи турниров своих организаторов.",
    "No such side in this match.": "В этом матче нет такой стороны.",
    "This player has no page on the site, so they can't be set as the winner.": "У этого игрока нет страницы на сайте, поэтому его нельзя сделать победителем.",
    # Mini games
    "You've played all of today's games. Come back tomorrow.": "Сегодняшние игры закончились. Возвращайтесь завтра.",
    "There aren't enough players for the game yet.": "Для игры пока не хватает игроков.",
    "You have no game running.": "У вас нет начатой игры.",
    "This round is over already.": "Этот раунд уже закончился.",
    # Admin
    "No member with this nickname.": "Участника с таким ником нет.",
    "You can't change your own role.": "Свою роль менять нельзя.",
    "This member is a super admin.": "Этот участник — супер-админ.",
    "Only a super admin can make someone an admin.": "Назначать админов может только супер-админ.",
    "Only a super admin can change an admin's role.": "Менять роль админа может только супер-админ.",
    "This member already has that role.": "У участника уже эта роль.",
    "You can't ban yourself.": "Себя заблокировать нельзя.",
    "A super admin can't be banned.": "Супер-админа заблокировать нельзя.",
    "Only a super admin can ban an admin.": "Заблокировать админа может только супер-админ.",
    "This member is already banned.": "Участник уже заблокирован.",
    "This member isn't banned.": "Участник не заблокирован.",
    "You can't change your own organizers.": "Своих организаторов менять нельзя.",
    "Only a super admin can change an admin's organizers.": "Менять организаторов админа может только супер-админ.",
    "No organizer with this id.": "Организатора с таким id нет.",
    "This member doesn't run this organizer.": "Этот участник не ведёт турниры этого организатора.",
    "This member is already a bet tester.": "Участник уже тестер ставок.",
    "No such API key.": "Такого API-ключа нет.",
    "Write a note for the key.": "Подпишите ключ заметкой.",
    "This API key is already revoked.": "Этот API-ключ уже отозван.",
    "Invalid or revoked API key.": "Неверный или отозванный API-ключ.",
    "The name has no letters or digits.": "В имени нет ни букв, ни цифр.",
    "This member isn't a bet tester.": "Участник не тестер ставок.",
    # Bets
    "Bets aren't open to you yet.": "Ставки вам пока недоступны.",
    "Your Discord account must be at least six months old to bet.": "Чтобы ставить, Discord-аккаунту должно быть не меньше полугода.",
    "Bets on this match are closed.": "Ставки на этот матч закрыты.",
    "Bets open in the month the match is played.": "Ставки открываются в месяц, когда играется матч.",
    "No bets on this match: a player has no Elo.": "Ставок на этот матч нет: у игрока нет Elo.",
    "You have already bet on the other player.": "Вы уже поставили на другого игрока.",
    "At most 500 points on one match.": "На один матч можно поставить не больше 500 баллов.",
    "Not enough points.": "Не хватает баллов.",
    "The odds have changed. Check them and bet again.": "Коэффициент изменился. Проверьте его и поставьте снова.",
    "This match is already settled.": "Этот матч уже рассчитан.",
    "The match hasn't started yet.": "Матч ещё не начался.",
    "Only the match's organizers and admins can set its result.": "Результат матча ставят только его организаторы и админы.",
    # Matches and players
    "No such match.": "Такого матча нет.",
    "No such tournament.": "Такого турнира нет.",
    "No such player.": "Такого игрока нет.",
    "No games in major tournaments.": "Нет игр в мейджор-турнирах.",
    "No games in tournaments since that date.": "Нет игр в турнирах с этой даты.",
    "No games in tournaments between those dates.": "Нет игр в турнирах за эти даты.",
    "This player didn't play that tournament.": "Игрок не участвовал в этом турнире.",
    "No roster for this player in that tournament.": "Нет ростера игрока на этом турнире.",
    # Matches of the day
    "The time needs a time zone.": "Время должно быть с часовым поясом.",
    "Pick two different players.": "Выберите двух разных игроков.",
    "No rated matches.": "Нет матчей с рейтингом Эло.",
    "No such scheduled match.": "Такого матча дня нет.",
    "Only its author or an admin can remove it.": "Удалить может только автор или админ.",
    "Only its author or an admin can edit it.": "Изменить может только автор или админ.",
    # Articles and news
    "No such article.": "Такой статьи нет.",
    "No such news.": "Такой новости нет.",
    "Write the news first.": "Сначала напишите новость.",
    "Only its author or an admin can change it.": "Изменить может только автор или админ.",
    "The article is empty.": "Статья пустая.",
    "The document is empty.": "Документ пустой.",
    "It has no translation.": "У статьи нет перевода.",
    "The document must be 20 MB or smaller.": "Документ должен быть не больше 20 МБ.",
    "That isn't a Word document (.docx).": "Это не документ Word (.docx).",
    "Couldn't read the document.": "Не удалось прочитать документ.",
    "The document unpacks to too much. Make it smaller, or with smaller pictures.": "Документ слишком большой в распакованном виде. Уменьшите его или картинки в нём.",
    # The data page (routers/data_admin.py)
    "That's the same account.": "Это тот же аккаунт.",
    "That's the same organizer.": "Это тот же организатор.",
    "Name a player: an id or a nickname.": "Укажите игрока: id или ник.",
    "Give the player a name.": "Укажите имя игрока.",
    "No such rule.": "Такого правила нет.",
    "No such off-site player.": "Такого игрока вне сайта нет.",
    "No such setting.": "Такой настройки нет.",
    "Expected pairs.": "Нужны пары значений.",
    "Every pair needs both sides filled in.": "В каждой паре заполните обе части.",
    "Expected a number for each class.": "Нужно число для каждого класса.",
    "Weights go from 0 to 2.": "Вес может быть от 0 до 2.",
    "Expected a list.": "Нужен список.",
    "Fill it in (up to 100 characters).": "Заполните (до 100 символов).",
    "Too long.": "Слишком длинно.",
    "The title is too long.": "Название слишком длинное.",
    "Only a tournament known by its bracket alone can be marked a team event here.": "Командным здесь можно отметить только турнир, известный лишь по сетке.",
    "That tournament isn't on the ignore list.": "Этого турнира нет в списке игнорируемых.",
    "Name the event's tournaments.": "Укажите турниры события.",
    "A tournament known by its bracket alone keeps the link it was added with.": "У турнира, известного лишь по сетке, остаётся ссылка, с которой его добавили.",
    "Give the start date too.": "Укажите и дату начала.",
}

# Messages with numbers or dates in them.
RU_PATTERNS = [
    (re.compile(r"Too many requests\. Try again in (\d+) min\."), r"Слишком много запросов. Попробуйте через \1 мин."),
    (re.compile(r"Ask for at most (\d+) days\."), r"Можно запросить не больше \1 дн."),
    (re.compile(r"Pick a time from today up to (\d+) days ahead\."), r"Выберите время от сегодня и до \1 дн. вперёд."),
    (re.compile(r"Write these places first: (.+)\."), r"Сначала напишите эти места: \1."),
    (re.compile(r"No player with id or nickname (.+)\."), r"Нет игрока с id или ником \1."),
    (
        re.compile(r"(.+) is several players \((.+)\); give the id instead\."),
        r"\1 — это несколько игроков (\2); укажите id.",
    ),
    (re.compile(r"No tournament with id or title (.+)\."), r"Нет турнира с id или названием \1."),
    (
        re.compile(r"(.+) isn't exactly one organizer \(an id or their name on the site\)\."),
        r"\1 — не ровно один организатор (нужен id или имя на сайте).",
    ),
    (re.compile(r"(.+) isn't exactly one player of (.+)\."), r"\1 — не ровно один игрок турнира «\2»."),
    (re.compile(r"(.+) has no letters or digits\."), r"В \1 нет букв или цифр."),
    (re.compile(r"Couldn't read the bracket: (.+)"), r"Не удалось прочитать сетку: \1"),
    (re.compile(r"not a Challonge bracket link: (.+)"), r"Это не ссылка на сетку Challonge: \1"),
]


# The data page's log (routers/data_admin.py, services/data_admin.py): what each change did.
RU_PATTERNS += [
    (re.compile(p), r)
    for p, r in [
        (r"Player (\S+): shown as (.+)\.", r"Игрок \1: показывается как \2."),
        (r"Player (\S+): back to the nickname from their games\.", r"Игрок \1: снова ник из его игр."),
        (r"Player (\S+) is on their own again\.", r"Игрок \1 снова отдельный аккаунт."),
        (r"Player (\S+) now counts as (\S+)\.", r"Игрок \1 теперь считается как \2."),
        (r"Bracket name (.+) is no longer tied to anyone\.", r"Ник из сетки \1 больше ни к кому не привязан."),
        (r"Bracket name (.+) is now player (\S+)\.", r"Ник из сетки \1 теперь игрок \2."),
        (r"(.+) may be suggested for (.+) again\.", r"\1 снова можно предлагать для \2."),
        (r"Off-site player (.+) added as (\S+)\.", r"Игрок вне сайта \1 добавлен как \2."),
        (
            r"Off-site player (.+) removed, with their bracket names\.",
            r"Игрок вне сайта \1 удалён вместе с никами из сеток.",
        ),
        (r"Tournament (\S+): titled (.+)\.", r"Турнир \1: название \2."),
        (r"(.+): not renamed\.", r"\1: не переименован."),
        (r"(.+): a major by the rule again\.", r"\1: мейджор снова по правилу."),
        (r"(.+): not a major\.", r"\1: не мейджор."),
        (r"(.+): a major\.", r"\1: мейджор."),
        (r"(.+): not a team event\.", r"\1: не командный."),
        (r"(.+): a team event\.", r"\1: командный."),
        (r"(.+): winner set by hand removed\.", r"\1: победитель, заданный вручную, убран."),
        (
            r"(.+): winner is (.+) \((\S+)\), used when the final has no result\.",
            r"\1: победитель \2 (\3), если у финала нет результата.",
        ),
        (r"(.+): no longer stages of an event\.", r"\1: больше не этапы события."),
        (
            r"(.+) deleted \((\d+) matches\); the sync won't bring it back\.",
            r"\1 удалён (матчей: \2); синхронизация его не вернёт.",
        ),
        (r"(.+): the sync imports it again within the hour\.", r"\1: синхронизация загрузит его снова в течение часа."),
        (r"Organizer (\S+): shown as on the site again\.", r"Организатор \1: снова как на сайте."),
        (
            r"Organizer (\S+): shown as (.+), counts as (\S+)\.",
            r"Организатор \1: показывается как \2, считается как \3.",
        ),
        (r"Organizer (\S+): shown as (.+)\.", r"Организатор \1: показывается как \2."),
        (r"Organizer (\S+): counts as (\S+)\.", r"Организатор \1: считается как \2."),
        (r"(.+): Challonge link removed\.", r"\1: ссылка на Challonge убрана."),
        (r"(.+): Challonge link (\S+)\.(.*)", r"\1: ссылка на Challonge \2.\3"),
        (r"(.+): added as (\S+), (.+)\.", r"\1: добавлен как \2, \3."),
    ]
]


def _settings_ru() -> dict[str, str]:
    from .services.site_settings import SPECS

    out = {}
    for spec in SPECS:
        en, ru = spec.label
        out[f"Setting «{en}» changed."] = f"Настройка «{ru}» изменена."
        out[f"Setting «{en}» back to its default."] = f"Настройка «{ru}»: снова по умолчанию."
    return out


RU.update(_settings_ru())


def request_lang(request: Request) -> str:
    lang = request.cookies.get("gitv-lang")
    if lang in ("en", "ru"):
        return lang
    return "ru" if request.headers.get("accept-language", "").lower().startswith("ru") else "en"


def translate(message: str, lang: str) -> str:
    if lang != "ru":
        return message
    if message in RU:
        return RU[message]
    for pattern, replacement in RU_PATTERNS:
        if pattern.fullmatch(message):
            return pattern.sub(replacement, message)
    return message
