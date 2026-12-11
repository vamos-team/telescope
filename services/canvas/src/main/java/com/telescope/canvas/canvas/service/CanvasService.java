package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.CanvasActivityResponse;
import com.telescope.canvas.canvas.dto.CanvasCreateRequest;
import com.telescope.canvas.canvas.dto.CanvasDetailResponse;
import com.telescope.canvas.canvas.dto.CanvasLinkResponse;
import com.telescope.canvas.canvas.dto.CanvasSharesResponse;
import com.telescope.canvas.canvas.dto.CanvasSnapshotLinkResponse;
import com.telescope.canvas.canvas.dto.CanvasSnapshotResponse;
import com.telescope.canvas.canvas.dto.CanvasSummaryResponse;
import com.telescope.canvas.canvas.dto.ShareMember;
import com.telescope.canvas.canvas.dto.ShareMemberResponse;
import com.telescope.canvas.canvas.dto.UserRef;
import com.telescope.canvas.canvas.entity.Canvas;
import com.telescope.canvas.canvas.entity.CanvasCard;
import com.telescope.canvas.canvas.entity.CanvasEvent;
import com.telescope.canvas.canvas.entity.CanvasLink;
import com.telescope.canvas.canvas.entity.CanvasRole;
import com.telescope.canvas.canvas.entity.CanvasShare;
import com.telescope.canvas.canvas.entity.CardKind;
import com.telescope.canvas.canvas.repository.CanvasCardRepository;
import com.telescope.canvas.canvas.repository.CanvasEventRepository;
import com.telescope.canvas.canvas.repository.CanvasLinkRepository;
import com.telescope.canvas.canvas.repository.CanvasRepository;
import com.telescope.canvas.canvas.repository.CanvasShareRepository;
import com.telescope.common.exception.BusinessException;
import com.telescope.common.exception.ErrorCode;
import com.telescope.common.web.RequestSource;
import lombok.RequiredArgsConstructor;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Clock;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;

/**
 * 캔버스 목록·생성·이름 변경·분기 변경·삭제·열기, 활동 로그, 공유 명단.
 * 카드·연결 조작은 {@link CanvasEventService}가 맡는다. 권한 규칙은 {@link CanvasAccessService}.
 */
@Service
@RequiredArgsConstructor
public class CanvasService {

    static final String SET_SHARE = "set_share";
    static final String SET_QUARTER = "set_quarter";
    static final String SET_NAME = "set_name";

    /** 활동 로그에 보이는 이벤트와 문구. 이동·행 선택처럼 잦고 사소한 조작은 남기지 않는다. */
    static final Map<String, String> ACTIVITY_TEXT = Map.ofEntries(
            Map.entry("add_card", "공시 표를 올림"), Map.entry("add_doc", "자료를 올림"),
            Map.entry("add_dash", "대시보드를 올림"),
            Map.entry("add_memo", "메모를 남김"), Map.entry("edit_memo", "메모를 고침"),
            Map.entry("add_summary", "AI 요약을 만듦"), Map.entry("update_summary", "AI 요약을 다시 만듦"),
            Map.entry("add_analyst_view", "애널리스트 Agent 카드를 만듦"),
            Map.entry("update_analyst_view", "애널리스트 Agent 카드를 다시 만듦"),
            Map.entry("set_card_memo", "카드 메모를 고침"), Map.entry("set_link_memo", "선 메모를 고침"),
            Map.entry("edit_cell", "값을 수정함"), Map.entry("create_compare", "비교 카드를 만듦"),
            Map.entry("confirm_mapping", "계정 대응을 확정함"), Map.entry("add_link", "카드를 연결함"),
            Map.entry("remove_link", "연결을 지움"),
            Map.entry("remove_card", "카드를 지움"), Map.entry(SET_SHARE, "공유 권한을 바꿈"),
            Map.entry(SET_QUARTER, "기준 시점을 바꿈"), Map.entry(SET_NAME, "이름을 바꿈"));

    private static final int ACTIVITY_LIMIT = 200;

    private final CanvasRepository canvasRepository;
    private final CanvasShareRepository shareRepository;
    private final CanvasCardRepository cardRepository;
    private final CanvasLinkRepository linkRepository;
    private final CanvasEventRepository eventRepository;
    private final CanvasAccessService access;
    private final CanvasPeople people;
    private final ApplicationEventPublisher publisher;
    private final Clock clock;

    /**
     * 내가 볼 수 있는 캔버스 목록(최근 수정 순).
     *
     * @param filter {@code all}(소유 + 초대받은) / {@code mine}(소유) / {@code shared}(초대받은)
     */
    @Transactional(readOnly = true)
    public List<CanvasSummaryResponse> list(Long userId, String filter) {
        List<Canvas> canvases = switch (filter == null ? "all" : filter) {
            case "all" -> canvasRepository.findVisible(userId);
            case "mine" -> canvasRepository.findOwned(userId);
            case "shared" -> canvasRepository.findShared(userId);
            default -> throw new BusinessException(ErrorCode.INVALID_INPUT, "filter: all, mine, shared 중 하나여야 합니다");
        };
        if (canvases.isEmpty()) {
            return List.of();
        }
        List<Long> ids = canvases.stream().map(Canvas::getId).toList();
        Map<Long, CanvasRole> invited = shareRepository.findByUserIdAndCanvasIdIn(userId, ids).stream()
                .collect(Collectors.toMap(CanvasShare::getCanvasId, CanvasShare::getRole));
        Map<Long, Long> counts = new HashMap<>();
        for (Object[] row : cardRepository.countByCanvasIds(ids)) {
            counts.put((Long) row[0], (Long) row[1]);
        }
        Map<Long, UserRef> refs = people.refs(canvases.stream().flatMap(c -> summaryPeople(c).stream()).toList());
        return canvases.stream()
                .map(c -> summary(c, c.getOwnerId().equals(userId) ? CanvasRole.OWNER : invited.get(c.getId()),
                        counts.getOrDefault(c.getId(), 0L), refs))
                .toList();
    }

    /**
     * 새 캔버스를 만든다. 만든 사람이 소유자가 되고, {@code editorIds}는 편집 권한으로 바로 초대된다.
     *
     * @throws BusinessException 없는 사용자를 초대하면 {@code 404 C002}
     */
    @Transactional
    public CanvasSummaryResponse create(Long userId, CanvasCreateRequest request) {
        return create(userId, request, RequestSource.WEB);
    }

    /**
     * {@link #create(Long, CanvasCreateRequest)}와 같고, 만든 요청을 보낸 곳({@link RequestSource}, #570)을 캔버스에 남긴다.
     * 만들기는 이벤트·요청 기록 행을 만들지 않아(#561 D29) 캔버스 행에 둔다. 표시용이다.
     */
    @Transactional
    public CanvasSummaryResponse create(Long userId, CanvasCreateRequest request, String source) {
        Canvas canvas = canvasRepository.save(Canvas.create(request.name(), request.quarter(), userId, source));
        Set<Long> editors = new LinkedHashSet<>(request.editorIds() == null ? List.of() : request.editorIds());
        editors.remove(userId);
        people.requireExist(editors);
        List<CanvasShare> shares = editors.stream().map(id -> CanvasShare.of(canvas.getId(), id, CanvasRole.EDIT)).toList();
        shareRepository.saveAllAndFlush(shares);
        return summary(canvas, CanvasRole.OWNER, 0, people.refs(summaryPeople(canvas)));
    }

    /**
     * 이름을 바꾼다(소유자·편집). 비면 "제목 없는 캔버스".
     * 저장할 때 캔버스 행의 모든 열(분기·이벤트 번호 포함)을 다시 쓰므로, 분기 변경·공유 변경처럼 행을 잠그고 읽어
     * 동시에 커밋된 다른 변경을 예전 값으로 덮어쓰지 않게 한다.
     *
     * @throws BusinessException 보기 권한이면 {@code 403 K002}, 권한이 없으면 {@code 403 K001}, 없거나 삭제된 캔버스면 {@code 404 C002}
     */
    @Transactional
    public CanvasSummaryResponse rename(Long canvasId, Long userId, String name) {
        return rename(canvasId, userId, name, RequestSource.WEB);
    }

    /**
     * {@link #rename(Long, Long, String)}와 같고, 보낸 곳({@link RequestSource})을 {@code set_name} 이벤트와 실시간 메시지에 남긴다(#930).
     * 분기 변경처럼 이벤트로 기록해 열어 둔 다른 화면의 이름도 바뀌게 한다. 정리한 이름이 지금과 같으면 이벤트와 수정 시각을 남기지 않는다.
     */
    @Transactional
    public CanvasSummaryResponse rename(Long canvasId, Long userId, String name, String source) {
        Canvas canvas = access.loadActiveForUpdate(canvasId);
        CanvasRole role = access.requireEdit(canvas, userId);
        String from = canvas.getName();
        if (canvas.rename(name)) {
            recordChange(canvas, userId, SET_NAME, from, canvas.getName(), source);
        }
        return summary(canvas, role, cardCount(canvasId), people.refs(summaryPeople(canvas)));
    }

    /**
     * 분기(기준 시점)를 바꾼다(소유자만, #616). research는 분석·카드 구성을 시작할 때 이 분기로 기준 시점을 계산하므로
     * 바꾼 뒤 시작한 작업부터 새 분기가 적용되고, 지난 결과는 저장된 기준 시점을 그대로 둔다.
     *
     * @throws BusinessException 소유자가 아니면 {@code 403 K002}, 권한이 없으면 {@code 403 K001}, 없거나 삭제된 캔버스면 {@code 404 C002}
     */
    @Transactional
    public CanvasSummaryResponse changeQuarter(Long canvasId, Long userId, String quarter) {
        return changeQuarter(canvasId, userId, quarter, RequestSource.WEB);
    }

    /**
     * {@link #changeQuarter(Long, Long, String)}와 같고, 보낸 곳({@link RequestSource})을 {@code set_quarter} 이벤트와
     * 실시간 메시지에 남긴다. 공유 변경처럼 이벤트로 기록해 활동 로그와 이벤트 번호 순서에 넣고, 커밋 뒤 다른 권한자에게 전달한다.
     * 같은 분기면 이벤트를 남기지 않는다(번호를 쓰지 않아 다른 화면이 다시 조회하지 않게).
     */
    @Transactional
    public CanvasSummaryResponse changeQuarter(Long canvasId, Long userId, String quarter, String source) {
        Canvas canvas = access.loadActiveForUpdate(canvasId);
        access.requireOwner(canvas, userId);
        String from = canvas.getQuarter();
        if (canvas.changeQuarter(quarter)) {
            recordChange(canvas, userId, SET_QUARTER, from, quarter, source);
        }
        return summary(canvas, CanvasRole.OWNER, cardCount(canvasId), people.refs(summaryPeople(canvas)));
    }

    /**
     * 캔버스 자체의 값(이름·분기)이 바뀐 사실을 {@code {type, from, to}} 이벤트 하나로 남기고 커밋 뒤 다른 권한자에게 전달한다.
     * 이벤트 번호를 발급하므로 캔버스 행을 잠근 트랜잭션 안에서만 부른다.
     */
    private void recordChange(Canvas canvas, Long userId, String type, String from, String to, String source) {
        canvas.markEdited(userId, LocalDateTime.now(clock));
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("type", type);
        payload.put("from", from);
        payload.put("to", to);
        long seq = canvas.nextSeq();
        UUID requestId = UUID.randomUUID();
        eventRepository.save(CanvasEvent.of(canvas.getId(), seq, requestId, userId, type, CanvasJson.write(payload), source));
        publisher.publishEvent(new CanvasEventsCommitted(canvas.getId(), seq, seq, requestId, people.ref(userId),
                List.of(payload), Map.of(), source));
    }

    /**
     * 캔버스를 지운다(소유자만). 행은 남기고 삭제 표시만 해서 이 캔버스로 만든 결과물이 참조를 잃지 않게 한다.
     * 커밋 뒤 실시간 전달(#83)이 다른 권한자의 구독을 끊는다.
     */
    @Transactional
    public void delete(Long canvasId, Long userId) {
        Canvas canvas = access.loadActiveForUpdate(canvasId);
        access.requireOwner(canvas, userId);
        canvas.delete(LocalDateTime.now(clock));
        Set<Long> members = shareRepository.findByCanvasIdOrderByIdAsc(canvasId).stream()
                .map(CanvasShare::getUserId).collect(Collectors.toCollection(LinkedHashSet::new));
        publisher.publishEvent(new CanvasAccessChanged(canvasId, members, Map.of(), true));
    }

    /**
     * 캔버스를 연다(권한자 모두). 서버에 저장된 상태를 그대로 돌려주므로 새로고침·재접속·서버 재시작 뒤에도 같다.
     * 일부를 복원하지 못해도(비교 원본이나 시각화의 비교 카드가 사라짐) 나머지를 돌려주고 {@code warnings}에 담는다.
     */
    @Transactional(readOnly = true)
    public CanvasDetailResponse open(Long canvasId, Long userId) {
        Canvas canvas = access.loadActive(canvasId);
        CanvasRole role = access.requireView(canvas, userId);
        List<CanvasCard> cards = cardRepository.findByCanvasIdOrderByCreatedAtAsc(canvasId);
        List<CanvasLink> linkRows = linkRepository.findByCanvasIdOrderByCreatedAtAsc(canvasId);
        // 카드 작성자·선 메모 작성자·소유자·마지막 수정자를 모아 한 번에 읽는다
        List<Long> personIds = new ArrayList<>(summaryPeople(canvas));
        cards.forEach(c -> {
            personIds.add(c.getCreatedBy());
            personIds.add(c.getMemoBy());
        });
        linkRows.forEach(l -> personIds.add(l.getMemoBy()));
        Map<Long, UserRef> refs = people.refs(personIds);

        List<String> warnings = new ArrayList<>();
        List<Map<String, Object>> cardViews = cardViews(cards, id -> CanvasPeople.of(refs, id), warnings);
        List<CanvasLinkResponse> links = linkRows.stream()
                .map(l -> new CanvasLinkResponse(l.getId(), l.getSourceCardId(), l.getTargetCardId(),
                        l.getMemo(), l.getMemoVersion(), CanvasPeople.of(refs, l.getMemoBy())))
                .toList();
        long cardCount = cards.stream().filter(c -> c.getKind() != CardKind.STAMP).count();  // 도장은 세지 않는다(#763)
        return new CanvasDetailResponse(summary(canvas, role, cardCount, refs), cardViews, links,
                canvas.getLastSeq(), warnings);
    }

    /**
     * 분석용 캔버스 상태(내부 API, 보기 권한 이상). 카드·연결·{@code lastSeq}를 한 시점에서 읽는다.
     *
     * <p>REPEATABLE READ: 이벤트 저장은 캔버스 행을 잠그고 {@code lastSeq}와 카드를 한 트랜잭션에서 바꾸지만(D4),
     * 기본 격리 수준에서는 캔버스 행과 카드를 읽는 사이에 커밋된 편집이 카드에만 보일 수 있다.
     * 사람은 ID만 담아 user 서비스를 부르지 않는다. 도장(#763)은 반응 표시라 분석 입력이 아니므로 빼고 준다.
     *
     * @throws BusinessException 없거나 삭제된 캔버스면 {@code 404 C002}, 권한이 없으면 {@code 403 K001}
     */
    @Transactional(readOnly = true, isolation = Isolation.REPEATABLE_READ)
    public CanvasSnapshotResponse snapshot(Long canvasId, Long userId) {
        Canvas canvas = access.loadActive(canvasId);
        access.requireView(canvas, userId);
        List<CanvasCard> cards = cardRepository.findByCanvasIdOrderByCreatedAtAsc(canvasId).stream()
                .filter(c -> c.getKind() != CardKind.STAMP).toList();
        List<CanvasLink> linkRows = linkRepository.findByCanvasIdOrderByCreatedAtAsc(canvasId);
        List<String> warnings = new ArrayList<>();
        List<Map<String, Object>> cardViews = cardViews(cards, id -> id, warnings);
        List<CanvasSnapshotLinkResponse> links = linkRows.stream()
                .map(l -> new CanvasSnapshotLinkResponse(l.getId(), l.getSourceCardId(), l.getTargetCardId(),
                        l.getMemo(), l.getMemoVersion(), l.getMemoBy()))
                .toList();
        return new CanvasSnapshotResponse(canvas.getId(), canvas.getQuarter(), canvas.getLastSeq(), cardViews, links, warnings);
    }

    /** 활동 로그(권한자 모두). 최근 순 200건. 작성자는 이벤트를 보낸 인증 사용자다. 도장 조작은 남기지 않는다(#773). */
    @Transactional(readOnly = true)
    public List<CanvasActivityResponse> activities(Long canvasId, Long userId) {
        Canvas canvas = access.loadActive(canvasId);
        access.requireView(canvas, userId);
        List<CanvasEvent> events = eventRepository.findActivities(canvasId, ACTIVITY_TEXT.keySet(), ACTIVITY_LIMIT);
        Map<Long, UserRef> refs = people.refs(events.stream().map(CanvasEvent::getAuthorId).toList());
        return events.stream()
                .map(e -> new CanvasActivityResponse(CanvasPeople.of(refs, e.getAuthorId()), ACTIVITY_TEXT.get(e.getType()),
                        cardIdOf(e), e.getCreatedAt(), e.getSource()))
                .toList();
    }

    /** 공유 명단(권한자 모두). 소유자는 {@code ownerId}·{@code owner}로만 나온다. 이름·부서를 함께 준다(#149). */
    @Transactional(readOnly = true)
    public CanvasSharesResponse shares(Long canvasId, Long userId) {
        Canvas canvas = access.loadActive(canvasId);
        access.requireView(canvas, userId);
        return sharesOf(canvas);
    }

    /**
     * 공유 명단을 통째로 바꾼다(소유자만). 목록에서 빠진 사람은 권한이 사라진다.
     * 변경은 이벤트({@code set_share})로 기록해 활동 로그와 이벤트 번호 순서에 들어가게 하고,
     * 커밋 뒤 실시간 전달(#83)이 권한이 사라진 사람의 구독을 끊는다.
     *
     * @throws BusinessException 소유자를 넣거나 같은 사람이 두 번 나오면 {@code 400 C001}, 없는 사용자면 {@code 404 C002}
     */
    @Transactional
    public CanvasSharesResponse replaceShares(Long canvasId, Long userId, List<ShareMember> members) {
        return replaceShares(canvasId, userId, members, RequestSource.WEB);
    }

    /**
     * {@link #replaceShares(Long, Long, List)}와 같고, 변경을 보낸 곳({@link RequestSource})을 {@code set_share} 이벤트와
     * 실시간 메시지에 남긴다(#561). 표시용이며 권한 판단은 지금처럼 소유자 여부로만 한다.
     */
    @Transactional
    public CanvasSharesResponse replaceShares(Long canvasId, Long userId, List<ShareMember> members, String source) {
        Canvas canvas = access.loadActiveForUpdate(canvasId);
        access.requireOwner(canvas, userId);
        Map<Long, CanvasRole> wanted = validateMembers(canvas, members);

        Map<Long, CanvasShare> current = shareRepository.findByCanvasIdOrderByIdAsc(canvasId).stream()
                .collect(Collectors.toMap(CanvasShare::getUserId, Function.identity()));
        Set<Long> revoked = new LinkedHashSet<>();
        Map<Long, CanvasRole> changed = new LinkedHashMap<>();
        for (CanvasShare share : current.values()) {
            CanvasRole role = wanted.get(share.getUserId());
            if (role == null) {
                shareRepository.delete(share);
                revoked.add(share.getUserId());
            } else if (role != share.getRole()) {
                share.changeRole(role);
                changed.put(share.getUserId(), role);
            }
        }
        List<CanvasShare> added = new ArrayList<>();
        wanted.forEach((id, role) -> {
            if (!current.containsKey(id)) {
                added.add(CanvasShare.of(canvasId, id, role));
                changed.put(id, role);
            }
        });
        people.requireExist(added.stream().map(CanvasShare::getUserId).toList());
        shareRepository.saveAllAndFlush(added);

        if (!revoked.isEmpty() || !changed.isEmpty()) {
            Map<String, Object> payload = new LinkedHashMap<>();
            payload.put("type", SET_SHARE);
            payload.put("members", members);
            long seq = canvas.nextSeq();
            UUID requestId = UUID.randomUUID();
            // 공유 변경도 보낸 곳을 남긴다(#561, 표시용). 요청 기록(canvas_request)은 만들지 않으므로 이벤트에만 둔다
            eventRepository.save(CanvasEvent.of(canvasId, seq, requestId, userId, SET_SHARE, CanvasJson.write(payload),
                    source));
            publisher.publishEvent(new CanvasEventsCommitted(canvasId, seq, seq, requestId, people.ref(userId),
                    List.of(payload), Map.of(), source));
            publisher.publishEvent(new CanvasAccessChanged(canvasId, revoked, changed, false));
        }
        return sharesOf(canvas);
    }

    private Map<Long, CanvasRole> validateMembers(Canvas canvas, List<ShareMember> members) {
        Map<Long, CanvasRole> wanted = new LinkedHashMap<>();
        for (ShareMember m : members) {
            if (m.userId().equals(canvas.getOwnerId())) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "members: 소유자는 공유 명단에 넣을 수 없습니다");
            }
            if (m.role() == CanvasRole.OWNER) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "members.role: edit 또는 view만 가능합니다");
            }
            if (wanted.put(m.userId(), m.role()) != null) {
                throw new BusinessException(ErrorCode.INVALID_INPUT, "members: 같은 사람이 두 번 있습니다");
            }
        }
        return wanted;
    }


    /** 공유 명단 응답. 소유자와 명단의 사람을 한 번에 읽어 이름·부서를 붙인다. */
    private CanvasSharesResponse sharesOf(Canvas canvas) {
        List<CanvasShare> shares = shareRepository.findByCanvasIdOrderByIdAsc(canvas.getId());
        List<Long> ids = new ArrayList<>(List.of(canvas.getOwnerId()));
        shares.forEach(s -> ids.add(s.getUserId()));
        Map<Long, UserRef> refs = people.refs(ids);
        List<ShareMemberResponse> members = shares.stream()
                .map(s -> ShareMemberResponse.of(s.getUserId(), s.getRole(), CanvasPeople.of(refs, s.getUserId())))
                .toList();
        return new CanvasSharesResponse(canvas.getOwnerId(), CanvasPeople.of(refs, canvas.getOwnerId()), members);
    }

    private long cardCount(Long canvasId) {
        return cardRepository.countByCanvasIds(List.of(canvasId)).stream()
                .findFirst().map(r -> (Long) r[1]).orElse(0L);
    }

    /** 목록 한 줄에 나오는 사람(소유자, 마지막 수정자). 이름을 한 번에 읽으려고 먼저 모은다. */
    private static List<Long> summaryPeople(Canvas c) {
        return List.of(c.getOwnerId(), updatedByOf(c));
    }

    /** 마지막으로 고친 사람. 아직 아무도 고치지 않았으면 소유자. */
    private static Long updatedByOf(Canvas c) {
        return c.getLastEditedBy() != null ? c.getLastEditedBy() : c.getOwnerId();
    }

    /** 목록 한 줄. 사람 이름은 미리 읽어 둔 표({@code refs})에서 꺼낸다. */
    private static CanvasSummaryResponse summary(Canvas c, CanvasRole myRole, long cardCount, Map<Long, UserRef> refs) {
        LocalDateTime updatedAt = c.getLastEditedAt() != null ? c.getLastEditedAt() : c.getCreatedAt();
        // TODO(#570): createdSource를 화면 어디에 보일지(목록 카드 배지 등)는 frontend가 정한다(#569에 문의). 정해지면
        //  응답 필드는 그대로 두고 화면만 붙이면 되며, 쓰지 않기로 하면 이 필드와 canvas.created_source를 정리한다
        return new CanvasSummaryResponse(c.getId(), c.getName(), c.getQuarter(), CanvasPeople.of(refs, c.getOwnerId()),
                myRole, updatedAt, CanvasPeople.of(refs, updatedByOf(c)), cardCount, c.getCreatedSource());
    }

    /** 카드 목록을 응답 모양으로 펴고, 복원하지 못한 이유를 {@code warnings}에 더한다. */
    private static List<Map<String, Object>> cardViews(List<CanvasCard> cards, Function<Long, Object> person,
                                                       List<String> warnings) {
        Set<String> cardIds = cards.stream().map(c -> c.getId().toString()).collect(Collectors.toSet());
        List<Map<String, Object>> views = new ArrayList<>();
        for (CanvasCard card : cards) {
            Map<String, Object> view = cardView(card, person);
            warnings.addAll(restoreWarnings(card, view, cardIds));
            views.add(view);
        }
        return views;
    }

    /** 카드 하나를 화면이 쓰는 모양(공통 필드 + 종류별 필드)으로 편다. 사람은 {@code person}이 정한 모양으로 담는다. */
    private static Map<String, Object> cardView(CanvasCard card, Function<Long, Object> person) {
        Map<String, Object> view = new LinkedHashMap<>();
        view.put("id", card.getId());
        view.put("kind", card.getKind());
        view.put("x", card.getX());
        view.put("y", card.getY());
        view.putAll(CanvasJson.readMap(card.getProps()));
        CardOrigin.fillDefaults(view);
        if (card.getKind() == CardKind.MEMO) {
            view.put("text", card.getText());
            view.put("textVersion", card.getTextVersion());
        } else {
            view.put("memo", card.getMemo());
            view.put("memoVersion", card.getMemoVersion());
            view.put("memoBy", card.getMemoBy() == null ? null : person.apply(card.getMemoBy()));
        }
        view.put("createdBy", card.getCreatedBy() == null ? null : person.apply(card.getCreatedBy()));
        return view;
    }

    /** 다른 카드를 가리키는 카드의 대상이 사라졌는지 확인한다. 표·문서 원본이 사라진 경우는 조회 서비스가 생기면 더한다. */
    private static List<String> restoreWarnings(CanvasCard card, Map<String, Object> view, Set<String> cardIds) {
        List<String> warnings = new ArrayList<>();
        boolean derived = card.getKind() == CardKind.COMPARE || card.getKind() == CardKind.CHART;
        if (derived && view.get("sources") instanceof List<?> sources) {
            Set<Object> missing = new HashSet<>(sources);
            missing.removeAll(cardIds);
            if (!missing.isEmpty()) {
                String name = card.getKind() == CardKind.CHART ? "시각화 카드 " : "비교 카드 ";
                warnings.add(name + card.getId() + "의 원본 카드 " + missing.size() + "개가 없습니다.");
            }
        }
        return warnings;
    }

    private static UUID cardIdOf(CanvasEvent event) {
        Object id = CanvasJson.readMap(event.getPayload()).get("cardId");
        try {
            return id == null ? null : UUID.fromString(id.toString());
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}
