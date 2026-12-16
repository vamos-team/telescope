package com.telescope.canvas.canvas.service;

import com.telescope.canvas.canvas.dto.UserRef;

import java.util.Collection;
import java.util.Map;

public interface UserDirectory {

    Map<Long, UserRef> find(Collection<Long> ids);

    /** 화면에 보일 이름·부서. 잠시 지난 값이어도 되는 곳에서 쓴다. 존재 확인에는 {@link #find}를 쓴다. */
    default Map<Long, UserRef> names(Collection<Long> ids) {
        return find(ids);
    }
}
