# Модель данных (сверено с кодом)

Таблицы PostgreSQL, как их создают миграции Django. Этот файл — источник правды для
описания БД в документации: если в документе другое имя поля или таблицы, верно то, что здесь.

## Расхождения со старым описанием БД и как они решены

| В документе | В коде | Решение |
|---|---|---|
| `reject_reason` | `listings_listing.rejection_reason` | Документ поправить: поле называется `rejection_reason` (так же в API). Причина отказа или блокировки; история решений — в `moderation_moderationdecision.reason`. |
| `volunteer_id` (кто принял вещи) | `warehouse_intake.accepted_by_id` | Документ поправить: поле `accepted_by_id` — это волонтёр или организатор, оформивший приём. Аналогично `warehouse_issue.issued_by_id` и `warehouse_writeoff.created_by_id`. |
| таблица `stock_items` | нет отдельной таблицы | Код доделан иначе: остаток не хранится, а считается из операций — принято (`warehouse_intakeitem`, кроме `for_recycling`) − выдано (`warehouse_issueitem`) − списано (`warehouse_writeoffitem`), по категориям верхнего уровня. Так остаток не может разойтись с историей. API: `GET /points/{id}/stock`. |
| таблицы смен | `shifts_shift`, `shifts_shiftsignup` | Код доделан: смены и записи на них есть (отметки прихода и ухода — `checked_in_at`, `checked_out_at`). |

## Таблицы

### Пользователи и роли
- **accounts_user** — участник: `phone` (уникален, пуст у вошедших через VK), `vk_id` (уникален), `avatar_url`, `email`, `email_confirmed`, `first_name`, `city`, `address`, `personal_data_agreed_at`, `is_active`, `is_staff` (администратор), `date_joined`.
- **roles_pointmembership** — роль в пункте: `user_id`, `point_id`, `role` (`volunteer` / `organizer`), одна запись на пару «участник — пункт». Права на пункт выдаёт django-guardian.
- **roles_rolerequest** — заявка на роль: `user_id`, `point_id`, `role`, `message`, `status` (`pending` / `approved` / `rejected`), `comment`, `decided_by_id`, `decided_at`.

### Пункты, склад, смены
- **points_point** — пункт приёма: `name`, `city`, `address`, `description`, `phone`, `location` (PostGIS), `work_hours`, `has_ramp`, `has_parking`, `exchange_formats`, `accepted_categories`, `is_active`.
- **points_pointschedule** — часы работы по дням недели: `point_id`, `weekday`, `opens`, `closes`.
- **warehouse_intake** / **warehouse_intakeitem** — приём вещей: `point_id`, `user_id` (кто сдал), `accepted_by_id`, `points_added`; вещи — `category_id`, `weight_kg`, `for_recycling`.
- **warehouse_issue** / **warehouse_issueitem** — выдача: `point_id`, `user_id` (кто получил), `issued_by_id`, `points_spent`; вещи — `category_id`, `weight_kg` (может быть пустым).
- **warehouse_writeoff** / **warehouse_writeoffitem** — списание: `point_id`, `created_by_id`, `reason`; вещи — `category_id`, `weight_kg`.
- **shifts_shift** — смена: `point_id`, `starts_at`, `ends_at`, `capacity`, `note`, `created_by_id`.
- **shifts_shiftsignup** — запись на смену: `shift_id`, `user_id`, `checked_in_at`, `checked_out_at`.

### Объявления и обмен
- **listings_category** — категории и подкатегории: `parent_id`, `slug`, `name`, `position`, `typical_weight_kg`, `points_per_kg`.
- **listings_listing** — объявление: `owner_id`, `title`, `description`, `category_id`, `subcategory_id`, `size`, `condition`, `city`, `deal_type` (`free` / `points` / `barter`), `price_points`, `status` (`draft`, `pending`, `active`, `rejected`, `blocked`, `completed`, `archived`), `rejection_reason`.
- **listings_listingphoto** — фото: `listing_id`, `url`, `position`.
- **listings_favorite** — лайки (избранное): `user_id`, `listing_id`, одна запись на пару.
- **exchanges_exchange** — обмен: `listing_id`, `giver_id`, `receiver_id`, `status`, `confirmed_by_giver`, `confirmed_by_receiver`, `price_points`, `completed_at`, `cancelled_at`. Баллы переходят, когда подтвердили обе стороны.

### Общение, модерация, уведомления
- **chat_chat** / **chat_message** — диалог по объявлению и сообщения.
- **chat_teammessage** — чат команды пункта: `point_id`, `sender_id`, `text`.
- **moderation_moderationdecision** — решения по объявлениям: `listing_id`, `admin_id`, `decision`, `reason`.
- **moderation_complaint** — жалобы: `author_id`, `listing_id`, `text`, `status`, `resolution`, `resolved_by_id`, `resolved_at`.
- **notifications_notification** — уведомления: `user_id`, `kind`, `text`, `url` (раздел сайта), `is_read`.
- **notifications_listingsubscription** — подписки на новые объявления: `user_id`, `category_id`, `deal_type`, `size`, `city` (пустое поле — «любое»).
- **notifications_listingalert**, **notifications_promotionreminder** — отметки «уже сообщили», чтобы не писать дважды.
- **reviews_review** — отзывы после завершённого обмена: `exchange_id`, `author_id`, `target_id`, `rating` (1–5), `text`, `is_hidden`; один от каждой стороны. Рейтинг = среднее по не скрытым отзывам.

### Информационный модуль
- **content_article** — статьи: `title`, `category` (`guide`, `prepare`, `care`, `eco`), `summary`, `body`, `is_published`, `author_id`.
- **content_promotion** — акции: `title`, `description`, `point_id`, `place`, `starts_at`, `ends_at`, `is_published`.

### Баллы и экоэффект
- **bonus_pointsentry** — журнал эко-баллов: `user_id`, `amount` (+/−), `reason` (`intake`, `issue`, `exchange`, `admin`), `event_key` (уникален для пользователя — повтор не начислит дважды). Баланс = сумма `amount`.
- **eco_userachievement** — полученные достижения: `user_id`, `code`, `earned_at`. Список и условия — в `apps/eco/achievements.py`.
- **eco_ecoevent** / **eco_ecoshare** — экоэффект события (кг, CO₂, вода, деньги) и участники, которым он засчитан.
